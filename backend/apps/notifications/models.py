
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Notification(models.Model):
    class NotificationType(models.TextChoices):
        TASK_ASSIGNED = "task_assigned", "Task Assigned"
        TASK_DUE = "task_due", "Task Due"
        TASK_OVERDUE = "task_overdue", "Task Overdue"
        REPORT_SUBMITTED = "report_submitted", "Report Submitted"
        REPORT_APPROVED = "report_approved", "Report Approved"
        REPORT_REVISION = "report_revision", "Report Revision Required"
        ATTENDANCE_REMINDER = "attendance_reminder", "Attendance Reminder"
        GENERAL = "general", "General"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        related_name="notifications",
    )

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )

    notification_type = models.CharField(
        max_length=30,
        choices=NotificationType.choices,
        default=NotificationType.GENERAL,
    )

    title = models.CharField(max_length=255)
    message = models.TextField()

    data = models.JSONField(default=dict, blank=True)

    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["organization", "recipient", "is_read"],
                name="notif_org_recipient_read_idx",
            ),
            models.Index(
                fields=["organization", "notification_type"],
                name="notification_type_idx",
            ),
        ]

    def __str__(self):
        return f"{self.title} - {self.recipient.email}"
