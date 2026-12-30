from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from rest_framework import status
from rest_framework.test import APIClient

from apps.organizations.models import Organization, Branch, Membership
from apps.employees.models import Employee
from apps.attendance.models import Attendance
from apps.tasks.models import Task, TaskAssignment
from apps.daily_reports.models import DailyReport


User = get_user_model()


class DashboardAPITestCase(TestCase):

    def setUp(self):
        self.client = APIClient()

        self.owner = User.objects.create_user(
            email="owner@example.com",
            password="TestPassword123!",
        )

        self.manager = User.objects.create_user(
            email="manager@example.com",
            password="TestPassword123!",
        )

        self.employee_user = User.objects.create_user(
            email="employee@example.com",
            password="TestPassword123!",
        )

        self.organization = Organization.objects.create(
            name="Demo Workforce",
            slug="demo-workforce",
        )

        self.branch = Branch.objects.create(
            organization=self.organization,
            name="Main Branch",
            code="MAIN",
        )

        self.other_branch = Branch.objects.create(
            organization=self.organization,
            name="Other Branch",
            code="OTHER",
        )

        self.owner_membership = Membership.objects.create(
            organization=self.organization,
            user=self.owner,
            role=Membership.Role.OWNER,
        )

        self.manager_membership = Membership.objects.create(
            organization=self.organization,
            user=self.manager,
            role=Membership.Role.MANAGER,
        )

        self.manager_membership.branches.add(self.branch)

        self.employee_membership = Membership.objects.create(
            organization=self.organization,
            user=self.employee_user,
            role=Membership.Role.EMPLOYEE,
        )

        self.employee = Employee.objects.create(
            organization=self.organization,
            branch=self.branch,
            user=self.employee_user,
            employee_id="EMP001",
            first_name="John",
            last_name="Doe",
            email="employee@example.com",
            joining_date=date.today(),
        )

        self.other_employee = Employee.objects.create(
            organization=self.organization,
            branch=self.other_branch,
            employee_id="EMP002",
            first_name="Jane",
            last_name="Smith",
            email="jane@example.com",
            joining_date=date.today(),
        )

        self.dashboard_url = (
            reverse("dashboard")
            + f"?organization_id={self.organization.id}"
        )

    def test_owner_can_access_organization_dashboard(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["role"], "owner")
        self.assertEqual(
            response.data["employees"]["total"],
            2,
        )
        self.assertEqual(
            response.data["branches"]["total"],
            2,
        )

    def test_manager_only_sees_assigned_branch_employees(self):
        today = timezone.localdate()

        # Attendance records in both branches.
        Attendance.objects.create(
            organization=self.organization,
            employee=self.employee,
            date=today,
            status=Attendance.Status.PRESENT,
        )
        Attendance.objects.create(
            organization=self.organization,
            employee=self.other_employee,
            date=today,
            status=Attendance.Status.PRESENT,
        )

        # Task assignments in both branches.
        main_task = Task.objects.create(
            organization=self.organization,
            created_by=self.owner,
            assignment_type=Task.AssignmentType.EMPLOYEE,
            title="Main branch task",
            priority=Task.Priority.HIGH,
        )
        other_task = Task.objects.create(
            organization=self.organization,
            created_by=self.owner,
            assignment_type=Task.AssignmentType.EMPLOYEE,
            title="Other branch task",
            priority=Task.Priority.HIGH,
        )

        TaskAssignment.objects.create(
            task=main_task,
            employee=self.employee,
            status=TaskAssignment.Status.PENDING,
        )
        TaskAssignment.objects.create(
            task=other_task,
            employee=self.other_employee,
            status=TaskAssignment.Status.PENDING,
        )

        # Daily reports in both branches.
        for employee in [self.employee, self.other_employee]:
            DailyReport.objects.create(
                organization=self.organization,
                employee=employee,
                report_date=today,
                summary="Completed daily activities.",
                hours_worked=Decimal("8.00"),
                status=DailyReport.Status.SUBMITTED,
            )

        self.client.force_authenticate(user=self.manager)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["role"], "manager")

        self.assertEqual(
            response.data["team"]["total_employees"],
            1,
        )
        self.assertEqual(
            response.data["attendance_today"]["total"],
            1,
        )
        self.assertEqual(
            response.data["tasks"]["total"],
            1,
        )
        self.assertEqual(
            response.data["daily_reports_today"]["total"],
            1,
        )


    def test_employee_can_access_personal_dashboard(self):
        self.client.force_authenticate(user=self.employee_user)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["role"], "employee")
        self.assertEqual(
            response.data["employee"]["employee_id"],
            "EMP001",
        )

    def test_organization_id_is_required(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_invalid_organization_id_is_rejected(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(
            reverse("dashboard") + "?organization_id=invalid"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_user_without_membership_cannot_access_dashboard(self):
        unauthorized_user = User.objects.create_user(
            email="unauthorized@example.com",
            password="TestPassword123!",
        )

        self.client.force_authenticate(user=unauthorized_user)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_unauthenticated_user_cannot_access_dashboard(self):
        response = self.client.get(self.dashboard_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )


    def test_owner_dashboard_returns_attendance_and_task_counts(self):
        today = timezone.localdate()

        Attendance.objects.create(
            organization=self.organization,
            employee=self.employee,
            date=today,
            status=Attendance.Status.PRESENT,
        )

        task = Task.objects.create(
            organization=self.organization,
            created_by=self.owner,
            assignment_type=Task.AssignmentType.EMPLOYEE,
            title="Complete project report",
            priority=Task.Priority.HIGH,
        )

        TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
            status=TaskAssignment.Status.COMPLETED,
            progress=100,
        )

        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["attendance_today"]["present"],
            1,
        )
        self.assertEqual(
            response.data["tasks"]["completed"],
            1,
        )

    def test_owner_dashboard_returns_daily_report_counts(self):
        DailyReport.objects.create(
            organization=self.organization,
            employee=self.employee,
            report_date=timezone.localdate(),
            summary="Completed daily activities.",
            hours_worked=Decimal("8.00"),
            status=DailyReport.Status.SUBMITTED,
        )

        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["daily_reports_today"]["submitted"],
            1,
        )

    def test_inactive_manager_membership_cannot_access_dashboard(self):
        self.manager_membership.is_active = False
        self.manager_membership.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.manager)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_employee_dashboard_only_shows_own_records(self):
        today = timezone.localdate()

        # Attendance for both employees.
        for employee in [self.employee, self.other_employee]:
            Attendance.objects.create(
                organization=self.organization,
                employee=employee,
                date=today,
                status=Attendance.Status.PRESENT,
            )

        # Tasks assigned to both employees.
        for employee in [self.employee, self.other_employee]:
            task = Task.objects.create(
                organization=self.organization,
                created_by=self.owner,
                assignment_type=Task.AssignmentType.EMPLOYEE,
                title=f"Task for {employee.employee_id}",
                priority=Task.Priority.HIGH,
            )
            TaskAssignment.objects.create(
                task=task,
                employee=employee,
                status=TaskAssignment.Status.PENDING,
            )

        # Daily reports for both employees.
        for employee in [self.employee, self.other_employee]:
            DailyReport.objects.create(
                organization=self.organization,
                employee=employee,
                report_date=today,
                summary="Completed daily activities.",
                hours_worked=Decimal("8.00"),
                status=DailyReport.Status.SUBMITTED,
            )

        self.client.force_authenticate(user=self.employee_user)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["attendance"]["total_records"],
            1,
        )
        self.assertEqual(
            response.data["tasks"]["total"],
            1,
        )
        self.assertEqual(
            response.data["daily_reports"]["total"],
            1,
        )
