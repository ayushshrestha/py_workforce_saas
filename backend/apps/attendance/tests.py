
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from rest_framework.test import APIClient

from apps.organizations.models import (
    Branch,
    Membership,
    Organization,
)
from apps.employees.models import Employee

from .models import Attendance


User = get_user_model()


class AttendanceAPITests(TestCase):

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

        self.branch = Branch.objects.create(
            organization=self.organization,
            name="Main Branch",
            code="MAIN",
        )

        self.employee_user = User.objects.create_user(
            email="employee@example.com",
            password="StrongPassword123!",
        )

        self.employee_membership = Membership.objects.create(
            organization=self.organization,
            user=self.employee_user,
            role=Membership.Role.EMPLOYEE,
        )

        self.employee = self.create_employee(
            employee_id="EMP001",
            user=self.employee_user,
            branch=self.branch,
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.employee_user)

        self.organization_id = self.organization.id

    def attendance_url(self, path=""):
        return (
            f"/api/attendance/{path}"
            f"?organization_id={self.organization_id}"
        )

    def create_employee(
        self,
        employee_id,
        user=None,
        branch=None,
    ):
        return Employee.objects.create(
            organization=self.organization,
            branch=branch,
            user=user,
            employee_id=employee_id,
            first_name=f"First{employee_id}",
            last_name="Test",
            email=f"{employee_id.lower()}@example.com",
            joining_date=timezone.localdate(),
        )

    def create_attendance(self, employee, attendance_date=None):
        return Attendance.objects.create(
            organization=self.organization,
            employee=employee,
            date=attendance_date or timezone.localdate(),
            clock_in=timezone.now(),
        )

    def test_employee_can_clock_in(self):
        response = self.client.post(
            self.attendance_url("clock-in/")
        )

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            Attendance.objects.filter(
                employee=self.employee,
                date=timezone.localdate(),
            ).exists()
        )

    def test_employee_cannot_clock_in_twice(self):
        self.client.post(self.attendance_url("clock-in/"))

        response = self.client.post(
            self.attendance_url("clock-in/")
        )

        self.assertEqual(response.status_code, 400)

    def test_employee_cannot_clock_out_before_clock_in(self):
        response = self.client.post(
            self.attendance_url("clock-out/")
        )

        self.assertEqual(response.status_code, 400)

    def test_employee_can_clock_out_after_clock_in(self):
        self.client.post(self.attendance_url("clock-in/"))

        response = self.client.post(
            self.attendance_url("clock-out/")
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.data["clock_out"])

    def test_employee_cannot_clock_out_twice(self):
        self.client.post(self.attendance_url("clock-in/"))
        self.client.post(self.attendance_url("clock-out/"))

        response = self.client.post(
            self.attendance_url("clock-out/")
        )

        self.assertEqual(response.status_code, 400)

    def test_employee_attendance_history_returns_attendance_records(self):
        self.create_attendance(self.employee)

        another_employee = self.create_employee(
            employee_id="EMP002",
            branch=self.branch,
        )

        self.create_attendance(
            another_employee,
            timezone.localdate() - timedelta(days=1),
        )

        response = self.client.get(
            self.attendance_url("my-history/")
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["employee"]),
            str(self.employee.id),
        )

    def test_employee_can_only_view_own_attendance(self):
        self.create_attendance(self.employee)

        another_employee = self.create_employee(
            employee_id="EMP003",
            branch=self.branch,
        )

        self.create_attendance(another_employee)

        response = self.client.get(
            self.attendance_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)

    def test_employee_cannot_create_attendance_manually(self):
        response = self.client.post(
            self.attendance_url(),
            {
                "employee": str(self.employee.id),
                "date": timezone.localdate().isoformat(),
                "status": Attendance.Status.PRESENT,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_user_without_organization_access_is_denied(self):
        other_user = User.objects.create_user(
            email="unauthorized@example.com",
            password="StrongPassword123!",
        )

        self.client.force_authenticate(user=other_user)

        response = self.client.get(
            self.attendance_url()
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_can_only_view_assigned_branch_attendance(self):
        manager_user = User.objects.create_user(
            email="manager@example.com",
            password="StrongPassword123!",
        )

        manager_membership = Membership.objects.create(
            organization=self.organization,
            user=manager_user,
            role=Membership.Role.MANAGER,
        )

        manager_membership.branches.add(self.branch)

        other_branch = Branch.objects.create(
            organization=self.organization,
            name="Second Branch",
            code="SECOND",
        )

        other_employee = self.create_employee(
            employee_id="EMP004",
            branch=other_branch,
        )

        assigned_record = self.create_attendance(self.employee)
        self.create_attendance(other_employee)

        self.client.force_authenticate(user=manager_user)

        response = self.client.get(
            self.attendance_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(assigned_record.id),
        )

    def test_manager_attendance_history_respects_branch_access(self):
        manager_user = User.objects.create_user(
            email="manager2@example.com",
            password="StrongPassword123!",
        )

        manager_membership = Membership.objects.create(
            organization=self.organization,
            user=manager_user,
            role=Membership.Role.MANAGER,
        )

        manager_membership.branches.add(self.branch)

        other_branch = Branch.objects.create(
            organization=self.organization,
            name="Third Branch",
            code="THIRD",
        )

        other_employee = self.create_employee(
            employee_id="EMP005",
            branch=other_branch,
        )

        assigned_record = self.create_attendance(self.employee)
        self.create_attendance(other_employee)

        self.client.force_authenticate(user=manager_user)

        response = self.client.get(
            self.attendance_url("my-history/")
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(assigned_record.id),
        )
