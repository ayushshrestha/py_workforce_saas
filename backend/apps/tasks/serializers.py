
from rest_framework import serializers

from apps.employees.models import Employee
from apps.organizations.models import Membership

from django.utils import timezone

from .models import Task, TaskAssignment


class TaskAssignmentSerializer(serializers.ModelSerializer):

    employee_name = serializers.SerializerMethodField()

    class Meta:
        model = TaskAssignment

        fields = [
            "id",
            "employee",
            "employee_name",
            "status",
            "progress",
            "completion_notes",
            "assigned_at",
            "completed_at",
            "updated_at",
        ]

        read_only_fields = fields

    def get_employee_name(self, obj):
        return f"{obj.employee.first_name} {obj.employee.last_name}"


class TaskSerializer(serializers.ModelSerializer):

    employee_ids = serializers.PrimaryKeyRelatedField(
        queryset=Employee.objects.all(),
        many=True,
        write_only=True,
        required=False,
    )

    assignments = serializers.SerializerMethodField()

    branch_name = serializers.SerializerMethodField()
    created_by_email = serializers.SerializerMethodField()
    assignment_count = serializers.SerializerMethodField()

    class Meta:
        model = Task

        fields = [
            "id",
            "organization",
            "branch",
            "branch_name",
            "assignment_type",
            "employee_ids",
            "assignments",
            "assignment_count",
            "created_by",
            "created_by_email",
            "title",
            "description",
            "priority",
            "due_date",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "organization",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def get_branch_name(self, obj):
        return obj.branch.name if obj.branch else None

    def get_created_by_email(self, obj):
        return obj.created_by.email

    def get_visible_assignments(self, obj):

        cached = getattr(obj, "_visible_assignments_cache", None)

        if cached is not None:
            return cached

        request = self.context.get("request")
        membership = self.context.get("task_membership")

        if not request or not request.user.is_authenticated:
            return []

        if not membership:
            return []

        # Reuse assignments already loaded by prefetch_related().
        prefetched = getattr(
            obj,
            "_prefetched_objects_cache",
            {}
        )

        if "assignments" in prefetched:
            assignments = list(prefetched["assignments"])
        else:
            assignments = list(
                obj.assignments.select_related("employee")
            )

        if membership.role == Membership.Role.EMPLOYEE:
            employee = self.context.get("task_employee")

            if not employee:
                obj._visible_assignments_cache = []
            else:
                obj._visible_assignments_cache = [
                    assignment
                    for assignment in assignments
                    if assignment.employee_id == employee.id
                ]

            return obj._visible_assignments_cache

        if membership.role == Membership.Role.MANAGER:
            branch_ids = self.context.get("task_branch_ids", set())

            obj._visible_assignments_cache = [
                assignment
                for assignment in assignments
                if assignment.employee.branch_id in branch_ids
            ]

            return obj._visible_assignments_cache

        obj._visible_assignments_cache = assignments
        return obj._visible_assignments_cache

    def get_assignments(self, obj):
        assignments = self.get_visible_assignments(obj)

        return TaskAssignmentSerializer(
            assignments,
            many=True,
            context=self.context,
        ).data

    def get_assignment_count(self, obj):
        return len(self.get_visible_assignments(obj))

    def validate(self, attrs):

        request = self.context["request"]

        organization_id = request.query_params.get("organization_id")

        if not organization_id:
            raise serializers.ValidationError({
                "organization_id": "This parameter is required."
            })

        try:
            organization_id = serializers.UUIDField().run_validation(
                organization_id
            )
        except serializers.ValidationError:
            raise serializers.ValidationError({
                "organization_id": "Provide a valid organization UUID."
            })

        membership = Membership.objects.filter(
            organization_id=organization_id,
            user=request.user,
            is_active=True,
        ).select_related("organization").first()

        if not membership:
            raise serializers.ValidationError(
                "You do not have access to this organization."
            )

        assignment_type = attrs.get(
            "assignment_type",
            Task.AssignmentType.EMPLOYEE,
        )

        branch = attrs.get("branch")
        employees = attrs.get("employee_ids", [])

        if assignment_type == Task.AssignmentType.BRANCH:

            if not branch:
                raise serializers.ValidationError({
                    "branch": "A branch is required for branch assignments."
                })

            if employees:
                raise serializers.ValidationError({
                    "employee_ids": (
                        "Employee IDs cannot be supplied for branch-wide "
                        "assignments."
                    )
                })

            if branch.organization_id != membership.organization_id:
                raise serializers.ValidationError({
                    "branch": "Branch must belong to this organization."
                })

            active_employees = Employee.objects.filter(
                organization=membership.organization,
                branch=branch,
                status=Employee.Status.ACTIVE,
            )

            if not active_employees.exists():
                raise serializers.ValidationError({
                    "branch": "This branch has no active employees."
                })

            if membership.role == Membership.Role.MANAGER:
                if not membership.branches.filter(
                    id=branch.id
                ).exists():
                    raise serializers.ValidationError({
                        "branch": (
                            "You can only assign tasks to your assigned branches."
                        )
                    })

        elif assignment_type == Task.AssignmentType.EMPLOYEE:

            if branch:
                raise serializers.ValidationError({
                    "branch": (
                        "Individual assignments must not specify a branch."
                    )
                })

            if not employees:
                raise serializers.ValidationError({
                    "employee_ids": (
                        "Select at least one employee for individual tasks."
                    )
                })

            if len({employee.id for employee in employees}) != len(employees):
                raise serializers.ValidationError({
                    "employee_ids": "Duplicate employees are not allowed."
                })

            for employee in employees:

                if employee.organization_id != membership.organization_id:
                    raise serializers.ValidationError({
                        "employee_ids": (
                            "All employees must belong to this organization."
                        )
                    })

                if employee.status != Employee.Status.ACTIVE:
                    raise serializers.ValidationError({
                        "employee_ids": (
                            "Tasks can only be assigned to active employees."
                        )
                    })

                if membership.role == Membership.Role.MANAGER:
                    if not employee.branch_id or not membership.branches.filter(
                        id=employee.branch_id
                    ).exists():
                        raise serializers.ValidationError({
                            "employee_ids": (
                                "You can only assign tasks to employees "
                                "in your assigned branches."
                            )
                        })

        return attrs

    def create(self, validated_data):

        employees = validated_data.pop("employee_ids", [])

        task = Task.objects.create(**validated_data)

        if task.assignment_type == Task.AssignmentType.BRANCH:

            employees = Employee.objects.filter(
                organization=task.organization,
                branch=task.branch,
                status=Employee.Status.ACTIVE,
            )

        assignments = [
            TaskAssignment(
                task=task,
                employee=employee,
            )
            for employee in employees
        ]

        TaskAssignment.objects.bulk_create(assignments)

        return task



class TaskUpdateSerializer(serializers.ModelSerializer):

    class Meta:
        model = Task

        fields = [
            "title",
            "description",
            "priority",
            "due_date",
        ]


class TaskAssignmentProgressSerializer(serializers.ModelSerializer):

    class Meta:
        model = TaskAssignment

        fields = [
            "progress",
            "status",
            "completion_notes",
        ]

        extra_kwargs = {
            "progress": {"required": False},
            "status": {"required": False},
            "completion_notes": {"required": False},
        }

    def validate(self, attrs):

        if not attrs:
            raise serializers.ValidationError(
                "Provide at least one field to update."
            )

        progress = attrs.get(
            "progress",
            self.instance.progress,
        )

        status = attrs.get(
            "status",
            self.instance.status,
        )

        if status == TaskAssignment.Status.COMPLETED:
            attrs["progress"] = 100

        elif (
            progress == 100
            and status != TaskAssignment.Status.CANCELLED
        ):
            attrs["status"] = TaskAssignment.Status.COMPLETED

        if (
            attrs.get("status", status)
            == TaskAssignment.Status.PENDING
            and progress > 0
        ):
            raise serializers.ValidationError({
                "progress": (
                    "Pending tasks cannot have progress above zero."
                )
            })

        return attrs

    def update(self, instance, validated_data):

        for field, value in validated_data.items():
            setattr(instance, field, value)

        if instance.status == TaskAssignment.Status.COMPLETED:
            instance.progress = 100

            if not instance.completed_at:
                instance.completed_at = timezone.now()

        else:
            instance.completed_at = None

        instance.save()

        return instance
