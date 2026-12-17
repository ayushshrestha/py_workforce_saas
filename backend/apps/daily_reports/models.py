
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class DailyReport(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        REVIEWED = "reviewed", "Reviewed"
        NEEDS_REVISION = "needs_revision", "Needs Revision"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        related_name="daily_reports",
    )

    employee = models.ForeignKey(
        "employees.Employee",
        on_delete=models.PROTECT,
        related_name="daily_reports",
    )

    report_date = models.DateField(
        default=timezone.localdate,
    )

    summary = models.TextField()

    achievements = models.TextField(blank=True)

    blockers = models.TextField(blank=True)

    hours_worked = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(24),
        ],
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    submitted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="daily_reports_reviewed",
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    manager_feedback = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-report_date", "-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["organization", "employee", "report_date"],
                name="unique_employee_daily_report",
            ),
            models.CheckConstraint(
                condition=(
                    Q(hours_worked__gte=0)
                    & Q(hours_worked__lte=24)
                ),
                name="daily_report_hours_0_24",
            ),
        ]

        indexes = [
            models.Index(
                fields=["organization", "report_date"],
                name="report_org_date_idx",
            ),
            models.Index(
                fields=["employee", "report_date"],
                name="report_emp_date_idx",
            ),
            models.Index(
                fields=["organization", "status"],
                name="report_org_status_idx",
            ),
        ]

    def clean(self):
        super().clean()

        if (
            self.employee_id
            and self.organization_id
            and self.employee.organization_id != self.organization_id
        ):
            raise ValidationError({
                "employee": "Employee must belong to this organization."
            })

    def __str__(self):
        return f"{self.employee} - {self.report_date}"


class DailyReportTask(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    report = models.ForeignKey(
        DailyReport,
        on_delete=models.CASCADE,
        related_name="task_entries",
    )

    task_assignment = models.ForeignKey(
        "tasks.TaskAssignment",
        on_delete=models.PROTECT,
        related_name="daily_report_entries",
    )

    work_summary = models.TextField(blank=True)

    hours_spent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(24),
        ],
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["report", "task_assignment"],
                name="unique_report_task_assignment",
            ),
            models.CheckConstraint(
                condition=(
                    Q(hours_spent__gte=0)
                    & Q(hours_spent__lte=24)
                ),
                name="report_task_hours_0_24",
            ),
        ]

        indexes = [
            models.Index(
                fields=["report", "created_at"],
                name="report_task_created_idx",
            ),
        ]

    def clean(self):
        super().clean()

        if self.report_id and self.task_assignment_id:

            if (
                self.report.organization_id
                != self.task_assignment.task.organization_id
            ):
                raise ValidationError({
                    "task_assignment": (
                        "Task must belong to the report organization."
                    )
                })

            if (
                self.report.employee_id
                != self.task_assignment.employee_id
            ):
                raise ValidationError({
                    "task_assignment": (
                        "Task must be assigned to the report employee."
                    )
                })

    def __str__(self):
        return f"{self.report} - {self.task_assignment.task.title}"


class DailyReportReview(models.Model):

    class Decision(models.TextChoices):
        APPROVED = "reviewed", "Approved"
        NEEDS_REVISION = "needs_revision", "Needs Revision"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    report = models.ForeignKey(
        DailyReport,
        on_delete=models.CASCADE,
        related_name="reviews",
    )

    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="daily_report_review_history",
    )

    decision = models.CharField(
        max_length=20,
        choices=Decision.choices,
    )

    feedback = models.TextField(blank=True)

    reviewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reviewed_at"]

        indexes = [
            models.Index(
                fields=["report", "reviewed_at"],
                name="report_review_history_idx",
            ),
        ]

    def __str__(self):
        return f"{self.report} - {self.get_decision_display()}"
