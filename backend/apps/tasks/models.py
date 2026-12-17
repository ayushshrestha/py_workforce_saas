
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class Task(models.Model):

    class AssignmentType(models.TextChoices):
        EMPLOYEE = "employee", "Individual Employee"
        BRANCH = "branch", "Entire Branch"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        related_name="tasks",
    )

    branch = models.ForeignKey(
        "organizations.Branch",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="tasks",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_tasks",
    )

    assignment_type = models.CharField(
        max_length=20,
        choices=AssignmentType.choices,
        default=AssignmentType.EMPLOYEE,
    )

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    priority = models.CharField(
        max_length=20,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )

    due_date = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

        indexes = [
            models.Index(
                fields=["organization", "assignment_type"],
                name="task_org_type_idx",
            ),
            models.Index(
                fields=["organization", "due_date"],
                name="task_org_due_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        assignment_type="employee",
                        branch__isnull=True,
                    )
                    | Q(
                        assignment_type="branch",
                        branch__isnull=False,
                    )
                ),
                name="task_assignment_type_branch_match",
            ),
        ]

    def clean(self):
        super().clean()

        if (
            self.branch_id
            and self.organization_id
            and self.branch.organization_id != self.organization_id
        ):
            raise ValidationError({
                "branch": "Branch must belong to this organization."
            })

    def __str__(self):
        return self.title


class TaskAssignment(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name="assignments",
    )

    employee = models.ForeignKey(
        "employees.Employee",
        on_delete=models.PROTECT,
        related_name="task_assignments",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    progress = models.PositiveSmallIntegerField(
        default=0,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(100),
        ],
    )

    completion_notes = models.TextField(blank=True)

    assigned_at = models.DateTimeField(auto_now_add=True)

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-assigned_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["task", "employee"],
                name="unique_employee_task_assignment",
            ),
            models.CheckConstraint(
                condition=Q(progress__gte=0) & Q(progress__lte=100),
                name="task_assignment_progress_0_100",
            ),
        ]

        indexes = [
            models.Index(
                fields=["employee", "status"],
                name="task_assign_emp_status_idx",
            ),
            models.Index(
                fields=["task", "status"],
                name="task_assign_task_status_idx",
            ),
        ]

    def clean(self):
        super().clean()

        if self.task_id and self.employee_id:
            if (
                self.task.organization_id
                != self.employee.organization_id
            ):
                raise ValidationError({
                    "employee": (
                        "Employee must belong to the task organization."
                    )
                })

            if (
                self.task.assignment_type == Task.AssignmentType.BRANCH
                and self.employee.branch_id != self.task.branch_id
            ):
                raise ValidationError({
                    "employee": (
                        "Employee must belong to the task's assigned branch."
                    )
                })

    def __str__(self):
        return f"{self.task.title} - {self.employee}"
