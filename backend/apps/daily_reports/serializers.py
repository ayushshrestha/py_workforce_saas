
from decimal import Decimal

from rest_framework import serializers

from apps.employees.models import Employee
from apps.organizations.models import Membership
from apps.tasks.models import TaskAssignment

from .models import (
    DailyReport,
    DailyReportTask,
    DailyReportReview,
)


class DailyReportTaskSerializer(serializers.ModelSerializer):

    task_title = serializers.CharField(
        source="task_assignment.task.title",
        read_only=True,
    )

    class Meta:
        model = DailyReportTask

        fields = [
            "id",
            "task_assignment",
            "task_title",
            "work_summary",
            "hours_spent",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "task_title",
            "created_at",
            "updated_at",
        ]

    def validate_task_assignment(self, assignment):
        return assignment


class DailyReportReviewSerializer(serializers.ModelSerializer):

    reviewer_name = serializers.SerializerMethodField()
    reviewer_email = serializers.EmailField(
        source="reviewer.email",
        read_only=True,
    )

    class Meta:
        model = DailyReportReview

        fields = [
            "id",
            "reviewer",
            "reviewer_name",
            "reviewer_email",
            "decision",
            "feedback",
            "reviewed_at",
        ]

        read_only_fields = fields

    def get_reviewer_name(self, obj):
        full_name = obj.reviewer.get_full_name()

        return full_name or obj.reviewer.email


class DailyReportSerializer(serializers.ModelSerializer):
 
    reviews = DailyReportReviewSerializer(
        many=True,
        read_only=True,
    )
 
    employee_name = serializers.SerializerMethodField()

    task_entries = DailyReportTaskSerializer(
        many=True,
        required=False,
    )

    class Meta:
        model = DailyReport

        fields = [
            "id",
            "organization",
            "employee",
            "employee_name",
            "report_date",
            "summary",
            "achievements",
            "blockers",
            "hours_worked",
            "status",
            "submitted_at",
            "task_entries",
            "reviewed_by",
            "reviewed_at",
            "manager_feedback",
            "reviews",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "organization",
            "employee",
            "employee_name",
            "status",
            "submitted_at",
            "reviewed_by",
            "reviewed_at",
            "manager_feedback",
            "created_at",
            "updated_at",
        ]

    def get_employee_name(self, obj):
        return (
            f"{obj.employee.first_name} "
            f"{obj.employee.last_name}"
        )

    def validate(self, attrs):

        request = self.context["request"]

        organization_id = request.query_params.get(
            "organization_id"
        )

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

        employee = Employee.objects.filter(
            organization=membership.organization,
            user=request.user,
        ).first()

        if not employee:
            raise serializers.ValidationError(
                "No employee profile is linked to this account."
            )

        if self.instance:
            if self.instance.employee_id != employee.id:
                raise serializers.ValidationError(
                    "You cannot modify another employee's report."
                )

            if self.instance.status not in [
                DailyReport.Status.DRAFT,
                DailyReport.Status.NEEDS_REVISION,
            ]:
                raise serializers.ValidationError(
                    "Only draft or revision-requested reports can be edited."
                )

        task_entries = attrs.get("task_entries", [])

        assignment_ids = []

        for entry in task_entries:

            assignment = entry["task_assignment"]

            if assignment.employee_id != employee.id:
                raise serializers.ValidationError({
                    "task_entries": (
                        "You can only report on your own assigned tasks."
                    )
                })

            if assignment.task.organization_id != membership.organization_id:
                raise serializers.ValidationError({
                    "task_entries": (
                        "Task must belong to your organization."
                    )
                })

            assignment_ids.append(assignment.id)

        if len(assignment_ids) != len(set(assignment_ids)):
            raise serializers.ValidationError({
                "task_entries": "Duplicate task entries are not allowed."
            })

        hours_worked = attrs.get(
            "hours_worked",
            self.instance.hours_worked
            if self.instance
            else Decimal("0"),
        )

        if task_entries:
            task_hours = sum(
                (
                    entry["hours_spent"]
                    for entry in task_entries
                ),
                Decimal("0"),
            )

            if task_hours > hours_worked:
                raise serializers.ValidationError({
                    "hours_worked": (
                        "Total task hours cannot exceed daily hours worked."
                    )
                })

        attrs["_organization"] = membership.organization
        attrs["_employee"] = employee

        return attrs

    def create(self, validated_data):

        task_entries = validated_data.pop("task_entries", [])

        organization = validated_data.pop("_organization")
        employee = validated_data.pop("_employee")

        report = DailyReport.objects.create(
            organization=organization,
            employee=employee,
            **validated_data,
        )

        DailyReportTask.objects.bulk_create([
            DailyReportTask(
                report=report,
                **entry,
            )
            for entry in task_entries
        ])

        return report

    def update(self, instance, validated_data):

        task_entries = validated_data.pop(
            "task_entries",
            None,
        )

        validated_data.pop("_organization", None)
        validated_data.pop("_employee", None)

        report = super().update(
            instance,
            validated_data,
        )

        if task_entries is not None:

            report.task_entries.all().delete()

            DailyReportTask.objects.bulk_create([
                DailyReportTask(
                    report=report,
                    **entry,
                )
                for entry in task_entries
            ])

        return report

class DailyReportReviewSerializer(serializers.Serializer):

    decision = serializers.ChoiceField(
        choices=[
            DailyReport.Status.REVIEWED,
            DailyReport.Status.NEEDS_REVISION,
        ],
    )

    manager_feedback = serializers.CharField(
        required=False,
        allow_blank=True,
        trim_whitespace=True,
    )

    def validate(self, attrs):

        decision = attrs["decision"]
        feedback = attrs.get("manager_feedback", "")

        if (
            decision == DailyReport.Status.NEEDS_REVISION
            and not feedback
        ):
            raise serializers.ValidationError({
                "manager_feedback": (
                    "Feedback is required when requesting revisions."
                )
            })

        return attrs
