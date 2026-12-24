
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient
from django.db import transaction

from apps.organizations.models import Organization, Branch, Membership
from apps.employees.models import Employee, Department, Designation


User = get_user_model()


class EmployeeSecurityTests(TestCase):

    def setUp(self):
        self.client = APIClient()

        # Create two separate organizations.
        self.org_a = Organization.objects.create(
            name="Test Organization A",
            slug="test-organization-a",
        )

        self.org_b = Organization.objects.create(
            name="Test Organization B",
            slug="test-organization-b",
        )

        # Create branches.
        self.branch_a = Branch.objects.create(
            organization=self.org_a,
            name="Main Branch",
            code="MAIN",
        )

        self.branch_b = Branch.objects.create(
            organization=self.org_a,
            name="Other Branch",
            code="OTHER",
        )

        self.foreign_branch = Branch.objects.create(
            organization=self.org_b,
            name="Foreign Branch",
            code="FOREIGN",
        )

        # Create users.
        self.owner = User.objects.create_user(
            email="owner@test.com",
            password="TestPassword123!",
        )

        self.manager = User.objects.create_user(
            email="manager@test.com",
            password="TestPassword123!",
        )

        self.employee_user = User.objects.create_user(
            email="employee@test.com",
            password="TestPassword123!",
        )

        self.other_employee_user = User.objects.create_user(
            email="other@test.com",
            password="TestPassword123!",
        )

        # Create organization memberships.
        Membership.objects.create(
            organization=self.org_a,
            user=self.owner,
            role=Membership.Role.OWNER,
        )

        manager_membership = Membership.objects.create(
            organization=self.org_a,
            user=self.manager,
            role=Membership.Role.MANAGER,
        )
        manager_membership.branches.add(self.branch_a)

        # Assign employee to Main Branch only.
        employee_membership = Membership.objects.create(
            organization=self.org_a,
            user=self.employee_user,
            role=Membership.Role.EMPLOYEE,
        )

        employee_membership.branches.add(self.branch_a)

        employee_membership = Membership.objects.get(
            organization=self.org_a,
            user=self.employee_user,
        )

        employee_membership.branches.add(self.branch_a)

        # Create foreign organization records.
        self.foreign_department = Department.objects.create(
            organization=self.org_b,
            name="Foreign Department",
        )

        self.foreign_designation = Designation.objects.create(
            organization=self.org_b,
            name="Foreign Designation",
        )

        self.department = Department.objects.create(
            organization=self.org_a,
            name="Human Resources",
        )

        self.designation = Designation.objects.create(
            organization=self.org_a,
            name="Manager",
        )

        # Create employees.
        self.employee = Employee.objects.create(
            organization=self.org_a,
            branch=self.branch_a,
            user=self.employee_user,
            employee_id="EMP001",
            first_name="Rahul",
            last_name="Sharma",
            email="employee@test.com",
            joining_date=date(2026, 1, 1),
            department=self.department,
            status=Employee.Status.ACTIVE,
            employment_type=Employee.EmploymentType.FULL_TIME,
        )

        self.other_employee = Employee.objects.create(
            organization=self.org_a,
            branch=self.branch_b,
            user=self.other_employee_user,
            employee_id="EMP002",
            first_name="Sita",
            last_name="Thapa",
            email="other@test.com",
            joining_date=date(2026, 1, 1),
            status=Employee.Status.INACTIVE,
            employment_type=Employee.EmploymentType.PART_TIME,
        )

        self.organization_id = str(self.org_a.id)

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    def test_employee_can_access_own_profile(self):
        self.authenticate(self.employee_user)

        response = self.client.get(
            "/api/employees/me/",
            {"organization_id": self.organization_id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["id"],
            str(self.employee.id),
        )

    def test_employee_cannot_access_another_profile(self):
        self.authenticate(self.employee_user)

        response = self.client.get(
            f"/api/employees/{self.other_employee.id}/",
            {"organization_id": self.organization_id},
        )

        self.assertEqual(response.status_code, 404)

    def test_employee_cannot_update_own_profile(self):
        self.authenticate(self.employee_user)

        response = self.client.patch(
            f"/api/employees/{self.employee.id}/",
            {"first_name": "Changed"},
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_cannot_access_employee_in_unassigned_branch(self):
        self.authenticate(self.manager)

        response = self.client.get(
            f"/api/employees/{self.other_employee.id}/",
            {"organization_id": self.organization_id},
        )

        self.assertEqual(response.status_code, 404)

    def test_manager_can_access_employee_in_assigned_branch(self):
        self.authenticate(self.manager)

        response = self.client.get(
            f"/api/employees/{self.employee.id}/",
            {"organization_id": self.organization_id},
        )

        self.assertEqual(response.status_code, 200)

        
    def test_owner_can_filter_employees_by_branch(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "branch": str(self.branch_a.id),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["id"],
            str(self.employee.id),
        )


    def test_owner_can_filter_employees_by_department(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "department": str(self.department.id),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["id"],
            str(self.employee.id),
        )


    def test_owner_can_filter_employees_by_status(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "status": Employee.Status.ACTIVE,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["id"],
            str(self.employee.id),
        )


    def test_owner_can_filter_employees_by_employment_type(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "employment_type": Employee.EmploymentType.PART_TIME,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["id"],
            str(self.other_employee.id),
        )


    def test_cross_organization_department_assignment_is_rejected(self):
        self.authenticate(self.owner)

        response = self.client.patch(
            f"/api/employees/{self.employee.id}/",
            {"department": str(self.foreign_department.id)},
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("department", response.data)

    def test_cross_organization_designation_assignment_is_rejected(self):
        self.authenticate(self.owner)

        response = self.client.patch(
            f"/api/employees/{self.employee.id}/",
            {"designation": str(self.foreign_designation.id)},
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("designation", response.data)

    def test_employee_cannot_create_employee(self):
        self.authenticate(self.employee_user)

        response = self.client.post(
            "/api/employees/",
            {
                "employee_id": "EMP003",
                "first_name": "New",
                "last_name": "Employee",
                "email": "new@test.com",
                "joining_date": "2026-01-01",
                "branch": str(self.branch_a.id),
            },
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_cannot_access_another_organization(self):
        self.authenticate(self.manager)

        response = self.client.get(
            "/api/employees/",
            {"organization_id": str(self.org_b.id)},
        )

        self.assertEqual(response.status_code, 403)


    def test_employee_can_view_departments(self):
        self.authenticate(self.employee_user)

        response = self.client.get(
            "/api/employees/departments/",
            {"organization_id": self.organization_id},
        )

        self.assertEqual(response.status_code, 200)

    def test_employee_cannot_create_department(self):
        self.authenticate(self.employee_user)

        response = self.client.post(
            "/api/employees/departments/",
            {
                "name": "New Department",
                "description": "Test department",
            },
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_cannot_create_department(self):
        self.authenticate(self.manager)

        response = self.client.post(
            "/api/employees/departments/",
            {
                "name": "New Department",
                "description": "Test department",
            },
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 403)


    def test_employee_can_view_designations(self):
        self.authenticate(self.employee_user)

        response = self.client.get(
            "/api/employees/designations/",
            {"organization_id": self.organization_id},
        )

        self.assertEqual(response.status_code, 200)

    def test_employee_cannot_create_designation(self):
        self.authenticate(self.employee_user)

        response = self.client.post(
            "/api/employees/designations/",
            {
                "name": "New Designation",
                "description": "Test designation",
            },
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_cannot_create_designation(self):
        self.authenticate(self.manager)

        response = self.client.post(
            "/api/employees/designations/",
            {
                "name": "New Designation",
                "description": "Test designation",
            },
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 403)


    def test_owner_can_view_all_branches(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/organizations/branches/",
            {"organization_id": self.organization_id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)

    def test_manager_can_view_only_assigned_branches(self):
        self.authenticate(self.manager)

        response = self.client.get(
            "/api/organizations/branches/",
            {"organization_id": self.organization_id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"],
            str(self.branch_a.id),
        )

    def test_employee_can_view_only_assigned_branches(self):
        self.authenticate(self.employee_user)

        response = self.client.get(
            "/api/organizations/branches/",
            {"organization_id": self.organization_id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"],
            str(self.branch_a.id),
        )



    def test_manager_cannot_update_branch(self):
        self.authenticate(self.manager)

        response = self.client.patch(
            f"/api/organizations/branches/{self.branch_a.id}/",
            {"name": "Changed Branch"},
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_cannot_update_branch(self):
        self.authenticate(self.employee_user)

        response = self.client.patch(
            f"/api/organizations/branches/{self.branch_a.id}/",
            {"name": "Changed Branch"},
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 403)



    def test_manager_cannot_delete_branch(self):
        self.authenticate(self.manager)

        response = self.client.delete(
            f"/api/organizations/branches/{self.branch_a.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_cannot_delete_branch(self):
            self.authenticate(self.manager)

            response = self.client.delete(
                f"/api/organizations/branches/{self.branch_a.id}/"
                f"?organization_id={self.organization_id}"
            )

            self.assertEqual(response.status_code, 403)


    def test_manager_cannot_access_foreign_organization_branch(self):
        self.authenticate(self.manager)

        response = self.client.get(
            f"/api/organizations/branches/{self.foreign_branch.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)


    def test_employee_cannot_access_foreign_organization_branch(self):
        self.authenticate(self.employee_user)

        response = self.client.get(
            f"/api/organizations/branches/{self.foreign_branch.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)


    def test_manager_cannot_view_unassigned_branch(self):
        self.authenticate(self.manager)

        response = self.client.get(
            f"/api/organizations/branches/{self.branch_b.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)


    def test_manager_cannot_update_unassigned_branch(self):
        self.authenticate(self.manager)

        response = self.client.patch(
            f"/api/organizations/branches/{self.branch_b.id}/"
            f"?organization_id={self.organization_id}",
            {
                "name": "Unauthorized Branch Update",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_manager_cannot_delete_unassigned_branch(self):
        self.authenticate(self.manager)

        response = self.client.delete(
            f"/api/organizations/branches/{self.branch_b.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)

        self.assertTrue(
            Branch.objects.filter(id=self.branch_b.id).exists()
        )

    def test_employee_cannot_view_unassigned_branch(self):
        self.authenticate(self.employee_user)

        response = self.client.get(
            f"/api/organizations/branches/{self.branch_b.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)

    def test_employee_cannot_update_unassigned_branch(self):
        self.authenticate(self.employee_user)

        response = self.client.patch(
            f"/api/organizations/branches/{self.branch_b.id}/"
            f"?organization_id={self.organization_id}",
            {
                "name": "Unauthorized Branch Update",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_employee_cannot_delete_unassigned_branch(self):
        self.authenticate(self.employee_user)

        response = self.client.delete(
            f"/api/organizations/branches/{self.branch_b.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)

        self.assertTrue(
            Branch.objects.filter(id=self.branch_b.id).exists()
        )

    def test_employee_cannot_delete_branch(self):
        self.authenticate(self.employee_user)

        response = self.client.delete(
            f"/api/organizations/branches/{self.branch_a.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_cannot_delete_branch(self):
        self.authenticate(self.manager)

        response = self.client.delete(
            f"/api/organizations/branches/{self.branch_a.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 403)

    def test_owner_can_delete_branch(self):
        self.authenticate(self.owner)

        branch_to_delete = Branch.objects.create(
            organization=self.org_a,
            name="Temporary Branch",
            code="TEMP",
        )

        response = self.client.delete(
            f"/api/organizations/branches/{branch_to_delete.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 204)

        self.assertFalse(
            Branch.objects.filter(id=branch_to_delete.id).exists()
        )

    def test_manager_cannot_delete_foreign_organization_branch(self):
        self.authenticate(self.manager)

        response = self.client.delete(
            f"/api/organizations/branches/{self.foreign_branch.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)

    def test_employee_cannot_delete_foreign_organization_branch(self):
        self.authenticate(self.employee_user)

        response = self.client.delete(
            f"/api/organizations/branches/{self.foreign_branch.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)

    def test_manager_cannot_delete_unassigned_branch(self):
        self.authenticate(self.manager)

        response = self.client.delete(
            f"/api/organizations/branches/{self.branch_b.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)

    def test_employee_cannot_delete_unassigned_branch(self):
        self.authenticate(self.employee_user)

        response = self.client.delete(
            f"/api/organizations/branches/{self.branch_b.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)

    def test_employee_cannot_delete_branch(self):
        self.authenticate(self.employee_user)

        response = self.client.delete(
            f"/api/organizations/branches/{self.branch_a.id}/"
            f"?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 403)

    def test_membership_cannot_add_foreign_organization_branch(self):
        membership = Membership.objects.get(
            organization=self.org_a,
            user=self.manager,
        )

        with self.assertRaises(ValidationError):
            with transaction.atomic():
                membership.branches.add(self.foreign_branch)



    def test_membership_cannot_set_foreign_organization_branch(self):
        membership = Membership.objects.get(
            organization=self.org_a,
            user=self.manager,
        )

        with self.assertRaises(ValidationError):
            with transaction.atomic():
                membership.branches.set([self.foreign_branch])


    def test_owner_cannot_filter_employees_by_foreign_branch(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "branch": str(self.foreign_branch.id),
            },
        )

        self.assertEqual(response.status_code, 400)


    def test_manager_cannot_filter_employees_by_unassigned_branch(self):
        self.authenticate(self.manager)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "branch": str(self.branch_b.id),
            },
        )

        self.assertEqual(response.status_code, 403)


    def test_owner_cannot_filter_employees_by_invalid_branch_uuid(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "branch": "invalid-uuid",
            },
        )

        self.assertEqual(response.status_code, 400)

    def test_owner_cannot_filter_employees_by_foreign_department(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "department": str(self.foreign_department.id),
            },
        )

        self.assertEqual(response.status_code, 400)

    def test_owner_cannot_filter_employees_by_invalid_department_uuid(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "department": "invalid-uuid",
            },
        )

        self.assertEqual(response.status_code, 400)


    def test_owner_cannot_filter_employees_by_invalid_status(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "status": "invalid_status",
            },
        )

        self.assertEqual(response.status_code, 400)

    def test_owner_cannot_filter_employees_by_invalid_employment_type(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "employment_type": "invalid_type",
            },
        )

        self.assertEqual(response.status_code, 400)


    def test_employee_cannot_filter_employees_by_branch(self):
        self.authenticate(self.employee_user)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "branch": str(self.branch_a.id),
            },
        )

        self.assertEqual(response.status_code, 403)


    def test_owner_can_combine_branch_and_status_filters(self):
        self.authenticate(self.owner)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "branch": str(self.branch_a.id),
                "status": "active",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["employee_id"],
            "EMP001",
        )

    def test_manager_can_combine_branch_and_status_filters(self):
        self.authenticate(self.manager)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "branch": str(self.branch_a.id),
                "status": "active",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["employee_id"],
            "EMP001",
        )

    def test_employee_cannot_access_other_employee_with_filters(self):
        self.authenticate(self.employee_user)

        response = self.client.get(
            "/api/employees/",
            {
                "organization_id": self.organization_id,
                "status": "inactive",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_cross_organization_branch_assignment_is_rejected(self):
        self.authenticate(self.owner)

        response = self.client.patch(
            f"/api/employees/{self.employee.id}/",
            {"branch": str(self.foreign_branch.id)},
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("branch", response.data)

    def test_cross_organization_manager_assignment_is_rejected(self):
        foreign_manager = Employee.objects.create(
            organization=self.org_b,
            employee_id="FOREIGNMGR",
            first_name="Foreign",
            last_name="Manager",
            email="foreign.manager@test.com",
            joining_date=date(2026, 1, 1),
        )

        self.authenticate(self.owner)

        response = self.client.patch(
            f"/api/employees/{self.employee.id}/",
            {"manager": str(foreign_manager.id)},
            format="json",
            QUERY_STRING=f"organization_id={self.organization_id}",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("manager", response.data)