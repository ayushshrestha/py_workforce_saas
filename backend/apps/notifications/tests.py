
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from rest_framework.test import APIClient

from apps.organizations.models import Membership, Organization

from .models import Notification


User = get_user_model()


class NotificationAPITests(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner@example.com",
            password="StrongPassword123!",
        )

        self.organization = Organization.objects.create(
            name="Test Organization",
            slug="test-organization",
            created_by=self.owner,
        )

        Membership.objects.create(
            organization=self.organization,
            user=self.owner,
            role=Membership.Role.OWNER,
        )

        self.employee_user = User.objects.create_user(
            email="employee@example.com",
            password="StrongPassword123!",
        )

        Membership.objects.create(
            organization=self.organization,
            user=self.employee_user,
            role=Membership.Role.EMPLOYEE,
        )

        self.employee_client = APIClient()
        self.employee_client.force_authenticate(
            user=self.employee_user
        )

        self.organization_id = self.organization.id

    def notification_url(self, path=""):
        return (
            f"/api/notifications/{path}"
            f"?organization_id={self.organization_id}"
        )

    def create_notification(
        self,
        recipient=None,
        notification_type=Notification.NotificationType.GENERAL,
        title="Test notification",
        is_read=False,
    ):
        return Notification.objects.create(
            organization=self.organization,
            recipient=recipient or self.employee_user,
            notification_type=notification_type,
            title=title,
            message="This is a test notification.",
            is_read=is_read,
            read_at=timezone.now() if is_read else None,
        )

    def test_employee_can_view_own_notifications(self):
        notification = self.create_notification()

        response = self.employee_client.get(
            self.notification_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(notification.id),
        )

    def test_employee_cannot_view_another_users_notifications(self):
        other_user = User.objects.create_user(
            email="other@example.com",
            password="StrongPassword123!",
        )

        self.create_notification(recipient=other_user)

        response = self.employee_client.get(
            self.notification_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_employee_can_filter_unread_notifications(self):
        self.create_notification(
            title="Unread notification",
        )

        self.create_notification(
            title="Read notification",
            is_read=True,
        )

        response = self.employee_client.get(
            self.notification_url() + "&unread=true"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["unread_count"], 1)
        self.assertFalse(response.data["results"][0]["is_read"])

    def test_employee_can_filter_read_notifications(self):
        self.create_notification(
            title="Unread notification",
        )

        self.create_notification(
            title="Read notification",
            is_read=True,
        )

        response = self.employee_client.get(
            self.notification_url() + "&unread=false"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertTrue(response.data["results"][0]["is_read"])

    def test_invalid_unread_filter_returns_400(self):
        response = self.employee_client.get(
            self.notification_url("?unread=something")
        )

        self.assertEqual(response.status_code, 400)

    def test_employee_can_mark_notification_as_read(self):
        notification = self.create_notification()

        response = self.employee_client.post(
            self.notification_url(
                f"{notification.id}/read/"
            )
        )

        self.assertEqual(response.status_code, 200)

        notification.refresh_from_db()

        self.assertTrue(notification.is_read)
        self.assertIsNotNone(notification.read_at)

    def test_marking_read_notification_again_is_safe(self):
        notification = self.create_notification(
            is_read=True,
        )

        original_read_at = notification.read_at

        response = self.employee_client.post(
            self.notification_url(
                f"{notification.id}/read/"
            )
        )

        self.assertEqual(response.status_code, 200)

        notification.refresh_from_db()

        self.assertEqual(notification.read_at, original_read_at)

    def test_employee_cannot_mark_another_users_notification_as_read(self):
        other_user = User.objects.create_user(
            email="other@example.com",
            password="StrongPassword123!",
        )

        notification = self.create_notification(
            recipient=other_user,
        )

        response = self.employee_client.post(
            self.notification_url(
                f"{notification.id}/read/"
            )
        )

        self.assertEqual(response.status_code, 404)

        notification.refresh_from_db()
        self.assertFalse(notification.is_read)

    def test_employee_cannot_mark_foreign_organization_notification_as_read(self):
        foreign_organization = Organization.objects.create(
            name="Foreign Organization",
            slug="foreign-organization",
            created_by=self.owner,
        )

        notification = Notification.objects.create(
            organization=foreign_organization,
            recipient=self.employee_user,
            title="Foreign notification",
            message="This belongs to another organization.",
        )

        response = self.employee_client.post(
            self.notification_url(
                f"{notification.id}/read/"
            )
        )

        self.assertEqual(response.status_code, 404)

        notification.refresh_from_db()
        self.assertFalse(notification.is_read)

    def test_employee_can_mark_all_notifications_as_read(self):
        self.create_notification(title="Notification one")
        self.create_notification(title="Notification two")
        self.create_notification(
            title="Already read",
            is_read=True,
        )

        response = self.employee_client.post(
            self.notification_url("read-all/")
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["updated_count"], 2)

        self.assertEqual(
            Notification.objects.filter(
                recipient=self.employee_user,
                organization=self.organization,
                is_read=False,
            ).count(),
            0,
        )

    def test_user_without_membership_cannot_view_notifications(self):
        unauthorized_user = User.objects.create_user(
            email="unauthorized@example.com",
            password="StrongPassword123!",
        )

        client = APIClient()
        client.force_authenticate(user=unauthorized_user)

        response = client.get(self.notification_url())

        self.assertEqual(response.status_code, 403)

    def test_organization_id_is_required(self):
        response = self.employee_client.get(
            "/api/notifications/"
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_organization_id_returns_400(self):
        response = self.employee_client.get(
            "/api/notifications/?organization_id=invalid"
        )

        self.assertEqual(response.status_code, 400)

    def test_unauthenticated_user_cannot_view_notifications(self):
        client = APIClient()

        response = client.get(self.notification_url())

        self.assertEqual(response.status_code, 401)

    def test_inactive_membership_cannot_access_notifications(self):
        membership = Membership.objects.get(
            user=self.employee_user,
            organization=self.organization,
        )
        membership.is_active = False
        membership.save(update_fields=["is_active"])

        response = self.employee_client.get(
            self.notification_url()
        )

        self.assertEqual(response.status_code, 403)

    def test_invalid_ordering_parameter_returns_400(self):
        response = self.employee_client.get(
            f"{self.notification_url()}&ordering=invalid_field"
        )

        self.assertEqual(response.status_code, 400)

    def test_mark_all_read_does_not_affect_other_users_notifications(self):
        own_notification = self.create_notification(
            title="My notification"
        )

        other_notification = self.create_notification(
            recipient=self.owner,
            title="Owner notification",
        )

        response = self.employee_client.post(
            self.notification_url("read-all/")
        )

        self.assertEqual(response.status_code, 200)

        own_notification.refresh_from_db()
        other_notification.refresh_from_db()

        self.assertTrue(own_notification.is_read)
        self.assertFalse(other_notification.is_read)
