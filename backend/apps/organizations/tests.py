from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.core.cache import cache

from rest_framework.test import APIClient

from .models import Organization, Membership, Branch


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

class BranchOrganizationIsolationTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.url = "/api/organizations/branches/"

        self.user_a = User.objects.create_user(
            email="owner_a@example.com",
            password="StrongPassword123!",
        )
        self.user_b = User.objects.create_user(
            email="owner_b@example.com",
            password="StrongPassword123!",
        )

        self.org_a = Organization.objects.create(
            name="Organization A",
        )
        self.org_b = Organization.objects.create(
            name="Organization B",
        )

        Membership.objects.create(
            organization=self.org_a,
            user=self.user_a,
            role=Membership.Role.OWNER,
        )
        Membership.objects.create(
            organization=self.org_b,
            user=self.user_b,
            role=Membership.Role.OWNER,
        )

        self.branch_b = Branch.objects.create(
            organization=self.org_b,
            name="Organization B Main Branch",
            code="B001",
        )

    def test_user_cannot_retrieve_another_organizations_branch(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(
            f"{self.url}{self.branch_b.id}/",
            {"organization_id": str(self.org_a.id)},
        )

        self.assertEqual(response.status_code, 404)

    def test_user_cannot_list_another_organizations_branches(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(
            self.url,
            {"organization_id": str(self.org_a.id)},
        )

        self.assertEqual(response.status_code, 200)

        branch_ids = [
            str(branch["id"])
            for branch in response.data["results"]
        ]

        self.assertNotIn(str(self.branch_b.id), branch_ids)

    def test_user_cannot_update_or_delete_another_organizations_branch(self):
        self.client.force_authenticate(user=self.user_a)

        detail_url = f"{self.url}{self.branch_b.id}/"
        params = {"organization_id": str(self.org_a.id)}

        update_response = self.client.patch(
            detail_url,
            {"name": "Unauthorized Update"},
            data_format="json",
            query_params=params,
        )

        self.assertEqual(update_response.status_code, 404)

        delete_response = self.client.delete(
            detail_url,
            query_params=params,
        )

        self.assertEqual(delete_response.status_code, 404)

        self.assertTrue(
            Branch.objects.filter(pk=self.branch_b.pk).exists()
        )

    def test_employee_cannot_create_branch(self):
        employee = User.objects.create_user(
            email="employee_a@example.com",
            password="StrongPassword123!",
        )

        Membership.objects.create(
            organization=self.org_a,
            user=employee,
            role=Membership.Role.EMPLOYEE,
        )

        self.client.force_authenticate(user=employee)

        response = self.client.post(
            f"{self.url}?organization_id={self.org_a.id}",
            {
                "name": "Unauthorized Branch",
                "code": "A002",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.assertFalse(
            Branch.objects.filter(
                organization=self.org_a,
                code="A002",
            ).exists()
        )
    def test_manager_cannot_create_branch(self):
        manager = User.objects.create_user(
            email="manager_a@example.com",
            password="StrongPassword123!",
        )

        Membership.objects.create(
            organization=self.org_a,
            user=manager,
            role=Membership.Role.MANAGER,
        )

        self.client.force_authenticate(user=manager)

        response = self.client.post(
            f"{self.url}?organization_id={self.org_a.id}",
            {
                "name": "Unauthorized Branch",
                "code": "A003",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.assertFalse(
            Branch.objects.filter(
                organization=self.org_a,
                code="A003",
            ).exists()
        )

    def test_manager_can_only_list_assigned_branches(self):
        manager = User.objects.create_user(
            email="manager_branches@example.com",
            password="StrongPassword123!",
        )

        membership = Membership.objects.create(
            organization=self.org_a,
            user=manager,
            role=Membership.Role.MANAGER,
        )

        assigned_branch = Branch.objects.create(
            organization=self.org_a,
            name="Assigned Branch",
            code="A002",
        )

        unassigned_branch = Branch.objects.create(
            organization=self.org_a,
            name="Unassigned Branch",
            code="A003",
        )

        membership.branches.add(assigned_branch)

        self.client.force_authenticate(user=manager)

        response = self.client.get(
            self.url,
            {"organization_id": str(self.org_a.id)},
        )

        self.assertEqual(response.status_code, 200)

        branch_ids = [
            str(branch["id"])
            for branch in response.data["results"]
        ]

        self.assertIn(str(assigned_branch.id), branch_ids)
        self.assertNotIn(str(unassigned_branch.id), branch_ids)

    def test_membership_cannot_be_assigned_branch_from_another_organization(self):
        from django.core.exceptions import ValidationError
        from django.db import transaction

        membership = Membership.objects.get(
            organization=self.org_a,
            user=self.user_a,
        )

        with self.assertRaises(ValidationError):
            with transaction.atomic():
                membership.branches.add(self.branch_b)

        self.assertFalse(
            membership.branches.filter(pk=self.branch_b.pk).exists()
        )

    def test_inactive_membership_cannot_access_branches(self):
        self.user_a_membership = Membership.objects.get(
            organization=self.org_a,
            user=self.user_a,
        )
        self.user_a_membership.is_active = False
        self.user_a_membership.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(
            self.url,
            {"organization_id": str(self.org_a.id)},
        )

        self.assertEqual(response.status_code, 403)


    def test_owner_can_create_branch(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            f"{self.url}?organization_id={self.org_a.id}",
            {
                "name": "New Authorized Branch",
                "code": "A004",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        self.assertTrue(
            Branch.objects.filter(
                organization=self.org_a,
                code="A004",
            ).exists()
        )

    def test_admin_can_create_branch(self):
        admin = User.objects.create_user(
            email="admin_a@example.com",
            password="StrongPassword123!",
        )

        Membership.objects.create(
            organization=self.org_a,
            user=admin,
            role=Membership.Role.ADMIN,
        )

        self.client.force_authenticate(user=admin)

        response = self.client.post(
            f"{self.url}?organization_id={self.org_a.id}",
            {
                "name": "Admin Created Branch",
                "code": "A005",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        self.assertTrue(
            Branch.objects.filter(
                organization=self.org_a,
                code="A005",
            ).exists()
        )

    def test_invalid_organization_id_returns_400(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(
            self.url,
            {"organization_id": "invalid-uuid"},
        )

        self.assertEqual(response.status_code, 400)

    def test_manager_cannot_update_or_delete_branch(self):
        manager = User.objects.create_user(
            email="manager_edit@example.com",
            password="StrongPassword123!",
        )

        Membership.objects.create(
            organization=self.org_a,
            user=manager,
            role=Membership.Role.MANAGER,
        )

        branch = Branch.objects.create(
            organization=self.org_a,
            name="Main Branch",
            code="A010",
        )

        self.client.force_authenticate(user=manager)

        membership = Membership.objects.get(
            organization=self.org_a,
            user=manager,
        )

        membership.branches.add(branch)

        params = {"organization_id": str(self.org_a.id)}
        detail_url = f"{self.url}{branch.id}/"

        update_response = self.client.patch(
            detail_url,
            {"name": "Unauthorized Update"},
            data_format="json",
            query_params=params,
        )

        self.assertEqual(update_response.status_code, 403)

        delete_response = self.client.delete(
            detail_url,
            query_params=params,
        )

        self.assertEqual(delete_response.status_code, 403)

        branch.refresh_from_db()
        self.assertEqual(branch.name, "Main Branch")
        self.assertTrue(
            Branch.objects.filter(pk=branch.pk).exists()
        )

    def test_employee_cannot_update_or_delete_branch(self):
        employee = User.objects.create_user(
            email="employee_edit@example.com",
            password="StrongPassword123!",
        )

        membership = Membership.objects.create(
            organization=self.org_a,
            user=employee,
            role=Membership.Role.EMPLOYEE,
        )

        branch = Branch.objects.create(
            organization=self.org_a,
            name="Employee Branch",
            code="A011",
        )

        membership.branches.add(branch)

        self.client.force_authenticate(user=employee)

        params = {"organization_id": str(self.org_a.id)}
        detail_url = f"{self.url}{branch.id}/"

        update_response = self.client.patch(
            detail_url,
            {"name": "Unauthorized Update"},
            data_format="json",
            query_params=params,
        )

        self.assertEqual(update_response.status_code, 403)

        delete_response = self.client.delete(
            detail_url,
            query_params=params,
        )

        self.assertEqual(delete_response.status_code, 403)

        branch.refresh_from_db()
        self.assertEqual(branch.name, "Employee Branch")
        self.assertTrue(
            Branch.objects.filter(pk=branch.pk).exists()
        )

    def test_invalid_organization_id_returns_400_for_branch_detail(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(
            f"{self.url}{self.branch_b.id}/",
            {"organization_id": "invalid-uuid"},
        )

        self.assertEqual(response.status_code, 400)
