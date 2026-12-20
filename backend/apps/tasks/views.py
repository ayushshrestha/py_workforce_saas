from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date

from rest_framework import generics, serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.employees.models import Employee
from apps.organizations.models import Branch, Membership

from .models import Task, TaskAssignment
from .serializers import (
    TaskSerializer,
    TaskUpdateSerializer,
    TaskAssignmentSerializer,
    TaskAssignmentProgressSerializer,
)


class TaskBaseView:

    def get_membership(self):

        if hasattr(self, "_membership"):
            return self._membership

        organization_id = self.request.query_params.get(
            "organization_id"
        )

        if not organization_id:
            raise ValidationError({
                "organization_id": "This parameter is required."
            })

        try:
            organization_id = serializers.UUIDField().run_validation(
                organization_id
            )
        except ValidationError:
            raise ValidationError({
                "organization_id": "Provide a valid organization UUID."
            })

        membership = Membership.objects.filter(
            organization_id=organization_id,
            user=self.request.user,
            is_active=True,
        ).select_related("organization").first()

        if not membership:
            raise PermissionDenied(
                "You do not have access to this organization."
            )

        self._membership = membership
        return self._membership

    def get_task_employee(self, membership):
        if not hasattr(self, "_task_employee"):
            self._task_employee = Employee.objects.filter(
                user=self.request.user,
                organization=membership.organization,
            ).first()

        return self._task_employee

    def get_serializer_context(self):
        context = super().get_serializer_context()

        membership = self.get_membership()

        context["task_membership"] = membership
        context["task_employee"] = None
        context["task_branch_ids"] = set()

        if membership.role == Membership.Role.EMPLOYEE:
            context["task_employee"] = self.get_task_employee(membership)

        elif membership.role == Membership.Role.MANAGER:
            context["task_branch_ids"] = set(
                membership.branches.values_list("id", flat=True)
            )

        return context

    def get_task_queryset(self):
        membership = self.get_membership()

        queryset = Task.objects.filter(
            organization=membership.organization
        ).select_related(
            "organization",
            "branch",
            "created_by",
        ).prefetch_related(
            "assignments__employee"
        )

        if membership.role == Membership.Role.EMPLOYEE:

            employee = Employee.objects.filter(
                user=self.request.user,
                organization=membership.organization,
            ).first()

            if not employee:
                raise PermissionDenied(
                    "No employee profile is linked to this account."
                )

            queryset = queryset.filter(
                assignments__employee=employee
            )

        elif membership.role == Membership.Role.MANAGER:

            queryset = queryset.filter(
                Q(branch__in=membership.branches.all())
                | Q(
                    assignments__employee__branch__in=(
                        membership.branches.all()
                    )
                )
            ).distinct()

        return queryset


class TaskListCreateView(
    TaskBaseView,
    generics.ListCreateAPIView,
):

    serializer_class = TaskSerializer
    permission_classes = [IsAuthenticated]


    ordering_fields = [
        "title",
        "priority",
        "status",
        "due_date",
        "created_at",
        "updated_at",
    ]
    ordering = ["-created_at"]


    def get_queryset(self):
        membership = self.get_membership()

        queryset = Task.objects.filter(
            organization=membership.organization
        ).select_related(
            "organization",
            "branch",
            "created_by",
        ).prefetch_related(
            "assignments__employee"
        )

        assignment_queryset = TaskAssignment.objects.filter(
            task_id=OuterRef("pk")
        )

        needs_assignment_filter = False
        employee_profile = None

        # Employee visibility
        if membership.role == Membership.Role.EMPLOYEE:
            employee_profile = self.get_task_employee(membership)

            if not employee_profile:
                raise PermissionDenied(
                    "No employee profile is linked to this account."
                )

            assignment_queryset = assignment_queryset.filter(
                employee=employee_profile
            )
            needs_assignment_filter = True

        # Manager visibility
        elif membership.role == Membership.Role.MANAGER:
            assigned_branches = membership.branches.all()

            assignment_queryset = assignment_queryset.filter(
                Q(employee__branch__in=assigned_branches)
                | Q(task__branch__in=assigned_branches)
            )
            needs_assignment_filter = True

        # Status filter
        status = self.request.query_params.get("status")

        if status:
            if status not in TaskAssignment.Status.values:
                raise ValidationError({
                    "status": "Invalid task status."
                })

            assignment_queryset = assignment_queryset.filter(
                status=status
            )
            needs_assignment_filter = True

        # Priority filter
        priority = self.request.query_params.get("priority")

        if priority:
            if priority not in Task.Priority.values:
                raise ValidationError({
                    "priority": "Invalid task priority."
                })

            queryset = queryset.filter(priority=priority)

        # Branch filter
        branch_id = self.request.query_params.get("branch")

        if branch_id:
            try:
                branch_id = serializers.UUIDField().run_validation(
                    branch_id
                )
            except ValidationError:
                raise ValidationError({
                    "branch": "Provide a valid branch UUID."
                })

            branch = Branch.objects.filter(
                id=branch_id,
                organization=membership.organization,
            ).first()

            if not branch:
                raise ValidationError({
                    "branch": "Branch does not belong to this organization."
                })

            if membership.role == Membership.Role.MANAGER:
                if not membership.branches.filter(
                    id=branch.id
                ).exists():
                    raise PermissionDenied(
                        "You cannot filter by an unassigned branch."
                    )

            if membership.role == Membership.Role.EMPLOYEE:
                if employee_profile.branch_id != branch.id:
                    raise PermissionDenied(
                        "You cannot access another branch."
                    )

            assignment_queryset = assignment_queryset.filter(
                Q(employee__branch=branch)
                | Q(task__branch=branch)
            )
            needs_assignment_filter = True

        # Employee filter
        employee_id = self.request.query_params.get("employee")

        if employee_id:
            try:
                employee_id = serializers.UUIDField().run_validation(
                    employee_id
                )
            except ValidationError:
                raise ValidationError({
                    "employee": "Provide a valid employee UUID."
                })

            employee = Employee.objects.filter(
                id=employee_id,
                organization=membership.organization,
            ).first()

            if not employee:
                raise ValidationError({
                    "employee": "Employee does not belong to this organization."
                })

            if membership.role == Membership.Role.EMPLOYEE:
                if employee.id != employee_profile.id:
                    raise PermissionDenied(
                        "You can only filter your own tasks."
                    )

            if membership.role == Membership.Role.MANAGER:
                if not membership.branches.filter(
                    id=employee.branch_id
                ).exists():
                    raise PermissionDenied(
                        "You cannot access this employee."
                    )

            assignment_queryset = assignment_queryset.filter(
                employee=employee
            )
            needs_assignment_filter = True

        # Overdue filter
        overdue = self.request.query_params.get("overdue")

        if overdue is not None:
            overdue = overdue.lower()
            now = timezone.now()

            if overdue == "true":
                assignment_queryset = assignment_queryset.filter(
                    task__due_date__lt=now,
                    status__in=[
                        TaskAssignment.Status.PENDING,
                        TaskAssignment.Status.IN_PROGRESS,
                    ],
                )

            elif overdue == "false":
                assignment_queryset = assignment_queryset.filter(
                    Q(task__due_date__isnull=True)
                    | Q(task__due_date__gte=now)
                    | Q(
                        status__in=[
                            TaskAssignment.Status.COMPLETED,
                            TaskAssignment.Status.CANCELLED,
                        ]
                    )
                )

            else:
                raise ValidationError({
                    "overdue": "Use true or false."
                })

            needs_assignment_filter = True

        # Deadline filters
        due_from = self.request.query_params.get("due_from")
        due_to = self.request.query_params.get("due_to")

        parsed_due_from = parse_date(due_from) if due_from else None
        parsed_due_to = parse_date(due_to) if due_to else None

        if due_from and not parsed_due_from:
            raise ValidationError({
                "due_from": "Use YYYY-MM-DD format."
            })

        if due_to and not parsed_due_to:
            raise ValidationError({
                "due_to": "Use YYYY-MM-DD format."
            })

        if parsed_due_from and parsed_due_to:
            if parsed_due_from > parsed_due_to:
                raise ValidationError({
                    "due_to": "Must be on or after due_from."
                })

        if parsed_due_from:
            queryset = queryset.filter(
                due_date__date__gte=parsed_due_from
            )

        if parsed_due_to:
            queryset = queryset.filter(
                due_date__date__lte=parsed_due_to
            )

        # Apply assignment filters to the same assignment record.
        if needs_assignment_filter:
            queryset = queryset.filter(
                Exists(assignment_queryset)
            )

        return queryset


    def perform_create(self, serializer):

        membership = self.get_membership()

        allowed_roles = [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
            Membership.Role.MANAGER,
        ]

        if membership.role not in allowed_roles:
            raise PermissionDenied(
                "You do not have permission to create tasks."
            )

        serializer.save(
            organization=membership.organization,
            created_by=self.request.user,
        )



class TaskDetailView(
    TaskBaseView,
    generics.RetrieveUpdateDestroyAPIView,
):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return self.get_task_queryset()

    def get_serializer_class(self):
        if self.request.method in ["PUT", "PATCH"]:
            return TaskUpdateSerializer

        return TaskSerializer

    def perform_update(self, serializer):
        membership = self.get_membership()

        allowed_roles = [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
            Membership.Role.MANAGER,
        ]

        if membership.role not in allowed_roles:
            raise PermissionDenied(
                "You do not have permission to edit tasks."
            )

        serializer.save()

    def perform_destroy(self, instance):
        membership = self.get_membership()

        allowed_roles = [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
            Membership.Role.MANAGER,
        ]

        if membership.role not in allowed_roles:
            raise PermissionDenied(
                "You do not have permission to delete tasks."
            )

        instance.delete()



class TaskAssignmentProgressView(
    TaskBaseView,
    APIView,
):

    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):

        membership = self.get_membership()

        assignment = get_object_or_404(
            TaskAssignment.objects.select_related(
                "task",
                "employee",
            ),
            pk=pk,
            task__organization=membership.organization,
        )

        # Employees can update only their own assignments.
        if membership.role == Membership.Role.EMPLOYEE:

            employee = Employee.objects.filter(
                user=request.user,
                organization=membership.organization,
            ).first()

            if not employee or assignment.employee_id != employee.id:
                raise PermissionDenied(
                    "You can only update your own task assignments."
                )

            if request.data.get("status") == TaskAssignment.Status.CANCELLED:
                raise PermissionDenied(
                    "Employees cannot cancel task assignments."
                )

        # Managers can update assignments only within assigned branches.
        elif membership.role == Membership.Role.MANAGER:

            if not membership.branches.filter(
                id=assignment.employee.branch_id
            ).exists():
                raise PermissionDenied(
                    "You can only manage assignments in your assigned branches."
                )

        elif membership.role not in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            raise PermissionDenied(
                "You do not have permission to update this assignment."
            )

        serializer = TaskAssignmentProgressSerializer(
            assignment,
            data=request.data,
            partial=True,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)
        assignment = serializer.save()

        return Response(
            TaskAssignmentSerializer(
                assignment,
                context={"request": request},
            ).data
        )
