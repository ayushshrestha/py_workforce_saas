from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.core.cache import cache

from rest_framework.test import APIClient

from .models import Organization, Membership


User = get_user_model()


class OrganizationRegistrationTests(TestCase):

    def setUp(self):
        cache.clear()

        self.client = APIClient()
        self.url = "/api/organizations/register/"

        self.payload = {
            "organization_name": "Test Pharmacy",
            "owner_name": "Test Owner",
            "email": "new.owner@example.com",
            "password": "StrongPassword123!",
        }

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )

    def test_registration_creates_organization_and_owner(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.url,
                self.payload,
                format="json",
            )

        self.assertEqual(response.status_code, 201)

        user = User.objects.get(email="new.owner@example.com")
        organization = Organization.objects.get(name="Test Pharmacy")

        membership = Membership.objects.get(
            organization=organization,
            user=user,
        )

        self.assertEqual(user.first_name, "Test Owner")
        self.assertTrue(user.check_password("StrongPassword123!"))
        self.assertNotEqual(user.password, "StrongPassword123!")
        self.assertFalse(user.is_active)

        self.assertEqual(organization.created_by, user)
        self.assertEqual(organization.slug, "test-pharmacy")

        self.assertEqual(membership.role, Membership.Role.OWNER)
        self.assertTrue(membership.is_active)

        self.assertNotIn("tokens", response.data)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            ["new.owner@example.com"],
        )
        self.assertIn(
            "/verify-email?uid=",
            mail.outbox[0].body,
        )

    def test_registration_rejects_existing_email(self):
        existing_user = User.objects.create_user(
            email="new.owner@example.com",
            password="ExistingPassword123!",
        )

        organization_count = Organization.objects.count()

        response = self.client.post(
            self.url,
            self.payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertEqual(
            User.objects.filter(
                email__iexact="new.owner@example.com"
            ).count(),
            1,
        )

        self.assertEqual(
            Organization.objects.count(),
            organization_count,
        )

        self.assertEqual(
            Membership.objects.filter(user=existing_user).count(),
            0,
        )

    def test_registration_rejects_missing_required_fields(self):
        response = self.client.post(
            self.url,
            {
                "organization_name": "Test Pharmacy",
                "email": "new.owner@example.com",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email="new.owner@example.com"
            ).exists()
        )

        self.assertFalse(
            Organization.objects.filter(
                name="Test Pharmacy"
            ).exists()
        )


    def test_registration_rejects_duplicate_organization_slug(self):
        Organization.objects.create(
            name="Existing Pharmacy",
            slug="existing-pharmacy",
        )

        payload = {
            **self.payload,
            "organization_name": "Existing Pharmacy!",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertEqual(Organization.objects.count(), 1)

        self.assertFalse(
            User.objects.filter(
                email="new.owner@example.com"
            ).exists()
        )

    def test_registration_rejects_invalid_organization_name(self):
        payload = {
            **self.payload,
            "organization_name": "!!!",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email="new.owner@example.com"
            ).exists()
        )

    def test_registration_rejects_invalid_email(self):
        payload = {
            **self.payload,
            "email": "invalid-email",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email="invalid-email"
            ).exists()
        )


    def test_registration_rejects_weak_password(self):
        payload = {
            **self.payload,
            "password": "weak",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email="new.owner@example.com"
            ).exists()
        )


    def test_registration_rejects_missing_payload(self):
        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email="new.owner@example.com"
            ).exists()
        )


    def test_registration_rejects_non_json_payload(self):
        response = self.client.post(
            self.url,
            "non-json-payload",
            content_type="text/plain",
        )

        self.assertEqual(response.status_code, 415)

        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(Organization.objects.count(), 0)


    def test_registration_rejects_duplicate_email_case_insensitive(self):
        User.objects.create_user(
            email="EXISTING.USER@EXAMPLE.COM",
        )

        payload = {
            **self.payload,
            "email": "existing.user@example.com",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertTrue(
            User.objects.filter(
                email__iexact="EXISTING.USER@EXAMPLE.COM"
            ).exists()
        )

    def test_registration_rejects_duplicate_organization_slug_case_insensitive(self):
        Organization.objects.create(
            name="Existing Pharmacy",
            slug="existing-pharmacy",
        )

        payload = {
            **self.payload,
            "organization_name": "Existing Pharmacy",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertEqual(Organization.objects.count(), 1)


    def test_registration_rejects_invalid_email_format(self):
        payload = {
            **self.payload,
            "email": "invalid-email-format",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email="invalid-email-format"
            ).exists()
        )


    def test_registration_rejects_blank_fields(self):
        payload = {
            "organization_name": "",
            "owner_name": "",
            "email": "",
            "password": "",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email=""
            ).exists()
        )

        self.assertFalse(
            Organization.objects.filter(
                name=""
            ).exists()
        )


    def test_registration_rejects_whitespace_fields(self):
        payload = {
            "organization_name": "   ",
            "owner_name": "   ",
            "email": "   ",
            "password": "   ",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email="   "
            ).exists()
        )

        self.assertFalse(
            Organization.objects.filter(
                name="   "
            ).exists()
        )


    def test_registration_rejects_special_characters_in_organization_name(self):
        payload = {
            **self.payload,
            "organization_name": "@@@###$$$",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )


        self.assertEqual(response.status_code, 400)


    def test_registration_rejects_special_characters_in_owner_name(self):
        payload = {
            **self.payload,
            "owner_name": "@@@###$$$",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, 400)


    def test_registration_rejects_special_characters_in_email(self):
        payload = {
            **self.payload,
            "email": "invalid@@@example.com",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)


    def test_registration_accepts_special_characters_in_password(self):
        payload = {
            **self.payload,
            "password": "invalid@@@password",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        user = User.objects.get(email=self.payload["email"])

        self.assertTrue(user.check_password("invalid@@@password"))


    def test_registration_rejects_common_password(self):
        payload = {
            **self.payload,
            "password": "password",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email="new.owner@example.com"
            ).exists()
        )


    def test_registration_rejects_password_similar_to_email(self):
        payload = {
            **self.payload,
            "password": "new.owner@example.com",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email="new.owner@example.com"
            ).exists()
        )


    def test_registration_rejects_password_similar_to_owner_name(self):
        payload = {
            **self.payload,
            "password": "TestOwner123!",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertFalse(
            User.objects.filter(
                email="new.owner@example.com"
            ).exists()
        )


    def test_registration_rate_limit_blocks_sixth_attempt(self):
        responses = []

        for attempt in range(6):
            payload = {
                **self.payload,
                "organization_name": f"Test Pharmacy {attempt}",
                "email": f"owner{attempt}@example.com",
            }

            response = self.client.post(
                self.url,
                payload,
                format="json",
            )

            responses.append(response.status_code)

        self.assertEqual(responses[:5], [201, 201, 201, 201, 201])
        self.assertEqual(responses[5], 429)

    def test_registration_normalizes_email_to_lowercase(self):
        payload = {
            **self.payload,
            "email": "NEW.OWNER@EXAMPLE.COM",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        self.assertTrue(
            User.objects.filter(
                email="new.owner@example.com"
            ).exists()
        )
