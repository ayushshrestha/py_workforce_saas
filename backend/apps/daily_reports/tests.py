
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
from apps.tasks.models import Task, TaskAssignment

from .models import DailyReport, DailyReportReview


User = get_user_model()


class DailyReportAPITests(TestCase):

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

        self.branch = Branch.objects.create(
            organization=self.organization,
            name="Main Branch",
            code="MAIN",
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

        self.employee = self.create_employee(
            "EMP001",
            "employee@example.com",
            self.employee_user,
            self.branch,
        )

        self.other_employee = self.create_employee(
            "EMP002",
            "other@example.com",
            None,
            self.branch,
        )

        self.employee_client = APIClient()
        self.employee_client.force_authenticate(
            user=self.employee_user
        )

        self.owner_client = APIClient()
        self.owner_client.force_authenticate(
            user=self.owner
        )

        self.organization_id = self.organization.id

    def create_employee(self, employee_id, email, user, branch):
        return Employee.objects.create(
            organization=self.organization,
            branch=branch,
            user=user,
            employee_id=employee_id,
            first_name=employee_id,
            last_name="Test",
            email=email,
            joining_date=timezone.localdate(),
            status=Employee.Status.ACTIVE,
        )

    def report_url(self, path=""):
        return (
            f"/api/daily-reports/{path}"
            f"?organization_id={self.organization_id}"
        )

    def create_task_assignment(self, employee=None):
        task = Task.objects.create(
            organization=self.organization,
            created_by=self.owner,
            title="Prepare daily report",
            assignment_type=Task.AssignmentType.EMPLOYEE,
        )

        return TaskAssignment.objects.create(
            task=task,
            employee=employee or self.employee,
        )

    def create_report(self, employee=None, report_date=None):
        return DailyReport.objects.create(
            organization=self.organization,
            employee=employee or self.employee,
            report_date=report_date or timezone.localdate(),
            summary="Completed daily work.",
            achievements="Finished assigned tasks.",
            blockers="",
            hours_worked=8,
        )

    def test_employee_can_create_daily_report(self):
        response = self.employee_client.post(
            self.report_url(),
            {
                "report_date": timezone.localdate().isoformat(),
                "summary": "Completed daily work.",
                "achievements": "Completed assigned tasks.",
                "blockers": "",
                "hours_worked": "8.00",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        report = DailyReport.objects.get(
            employee=self.employee
        )

        self.assertEqual(
            report.organization,
            self.organization,
        )

        self.assertEqual(
            report.status,
            DailyReport.Status.DRAFT,
        )

    def test_employee_can_link_own_assigned_task(self):
        assignment = self.create_task_assignment()

        response = self.employee_client.post(
            self.report_url(),
            {
                "report_date": timezone.localdate().isoformat(),
                "summary": "Worked on assigned task.",
                "hours_worked": "8.00",
                "task_entries": [
                    {
                        "task_assignment": str(assignment.id),
                        "work_summary": "Completed initial work.",
                        "hours_spent": "3.00",
                    }
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        report = DailyReport.objects.get(
            employee=self.employee
        )

        self.assertEqual(report.task_entries.count(), 1)

    def test_employee_cannot_link_another_employee_task(self):
        assignment = self.create_task_assignment(
            employee=self.other_employee
        )

        response = self.employee_client.post(
            self.report_url(),
            {
                "report_date": timezone.localdate().isoformat(),
                "summary": "Attempted unauthorized report.",
                "hours_worked": "8.00",
                "task_entries": [
                    {
                        "task_assignment": str(assignment.id),
                        "work_summary": "Other employee task.",
                        "hours_spent": "2.00",
                    }
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_task_hours_cannot_exceed_daily_hours(self):
        assignment = self.create_task_assignment()

        response = self.employee_client.post(
            self.report_url(),
            {
                "report_date": timezone.localdate().isoformat(),
                "summary": "Daily work.",
                "hours_worked": "2.00",
                "task_entries": [
                    {
                        "task_assignment": str(assignment.id),
                        "work_summary": "Task work.",
                        "hours_spent": "3.00",
                    }
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            DailyReport.objects.filter(
                employee=self.employee
            ).exists()
        )

    def test_employee_can_view_own_reports(self):
        report = self.create_report()

        other_report = self.create_report(
            employee=self.other_employee,
            report_date=timezone.localdate()
            - timezone.timedelta(days=1),
        )

        response = self.employee_client.get(
            self.report_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(report.id),
        )

    def test_employee_cannot_view_another_employee_report(self):
        report = self.create_report(
            employee=self.other_employee,
        )

        response = self.employee_client.get(
            self.report_url(f"{report.id}/")
        )

        self.assertEqual(response.status_code, 404)

    def test_employee_can_submit_draft_report(self):
        report = self.create_report()

        response = self.employee_client.post(
            self.report_url(f"{report.id}/submit/")
        )

        self.assertEqual(response.status_code, 200)

        report.refresh_from_db()

        self.assertEqual(
            report.status,
            DailyReport.Status.SUBMITTED,
        )

        self.assertIsNotNone(report.submitted_at)

    def test_submitted_report_cannot_be_resubmitted(self):
        report = self.create_report()

        report.status = DailyReport.Status.SUBMITTED
        report.submitted_at = timezone.now()
        report.save()

        response = self.employee_client.post(
            self.report_url(f"{report.id}/submit/")
        )

        self.assertEqual(response.status_code, 400)

    def test_submitted_report_cannot_be_edited(self):
        report = self.create_report()

        report.status = DailyReport.Status.SUBMITTED
        report.submitted_at = timezone.now()
        report.save()

        response = self.employee_client.patch(
            self.report_url(f"{report.id}/"),
            {
                "summary": "Attempted modification.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_manager_can_only_view_reports_in_assigned_branches(self):
        manager_user = User.objects.create_user(
            email="manager@example.com",
            password="StrongPassword123!",
        )

        membership = Membership.objects.create(
            organization=self.organization,
            user=manager_user,
            role=Membership.Role.MANAGER,
        )

        membership.branches.add(self.branch)

        other_branch = Branch.objects.create(
            organization=self.organization,
            name="Second Branch",
            code="SECOND",
        )

        third_employee = self.create_employee(
            "EMP003",
            "third@example.com",
            None,
            other_branch,
        )

        assigned_report = self.create_report(
            employee=self.employee,
        )

        self.create_report(
            employee=third_employee,
            report_date=timezone.localdate()
            - timezone.timedelta(days=1),
        )

        manager_client = APIClient()
        manager_client.force_authenticate(user=manager_user)

        response = manager_client.get(
            self.report_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(assigned_report.id),
        )

    def test_user_without_membership_cannot_view_reports(self):
        unauthorized_user = User.objects.create_user(
            email="unauthorized@example.com",
            password="StrongPassword123!",
        )

        client = APIClient()
        client.force_authenticate(user=unauthorized_user)

        response = client.get(self.report_url())

        self.assertEqual(response.status_code, 403)


    def create_manager_client(self, email="manager@example.com"):
        manager_user = User.objects.create_user(
            email=email,
            password="StrongPassword123!",
        )

        membership = Membership.objects.create(
            organization=self.organization,
            user=manager_user,
            role=Membership.Role.MANAGER,
        )

        membership.branches.add(self.branch)

        client = APIClient()
        client.force_authenticate(user=manager_user)

        return client, manager_user

    def test_manager_can_approve_submitted_report(self):
        report = self.create_report()
        report.status = DailyReport.Status.SUBMITTED
        report.submitted_at = timezone.now()
        report.save()

        manager_client, manager_user = self.create_manager_client()

        response = manager_client.post(
            self.report_url(f"{report.id}/review/"),
            {
                "decision": DailyReport.Status.REVIEWED,
                "manager_feedback": "Good work. Approved.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        report.refresh_from_db()

        self.assertEqual(report.status, DailyReport.Status.REVIEWED)
        self.assertEqual(report.reviewed_by, manager_user)
        self.assertIsNotNone(report.reviewed_at)
        self.assertEqual(
            report.manager_feedback,
            "Good work. Approved.",
        )

    def test_manager_can_request_report_revision(self):
        report = self.create_report()
        report.status = DailyReport.Status.SUBMITTED
        report.submitted_at = timezone.now()
        report.save()

        manager_client, manager_user = self.create_manager_client()

        response = manager_client.post(
            self.report_url(f"{report.id}/review/"),
            {
                "decision": DailyReport.Status.NEEDS_REVISION,
                "manager_feedback": "Please provide more work details.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        report.refresh_from_db()

        self.assertEqual(
            report.status,
            DailyReport.Status.NEEDS_REVISION,
        )
        self.assertEqual(report.reviewed_by, manager_user)
        self.assertEqual(
            report.manager_feedback,
            "Please provide more work details.",
        )

    def test_revision_request_requires_feedback(self):
        report = self.create_report()
        report.status = DailyReport.Status.SUBMITTED
        report.submitted_at = timezone.now()
        report.save()

        manager_client, manager_user = self.create_manager_client()

        response = manager_client.post(
            self.report_url(f"{report.id}/review/"),
            {
                "decision": DailyReport.Status.NEEDS_REVISION,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        report.refresh_from_db()

        self.assertEqual(
            report.status,
            DailyReport.Status.SUBMITTED,
        )

    def test_employee_cannot_review_daily_report(self):
        report = self.create_report()
        report.status = DailyReport.Status.SUBMITTED
        report.submitted_at = timezone.now()
        report.save()

        response = self.employee_client.post(
            self.report_url(f"{report.id}/review/"),
            {
                "decision": DailyReport.Status.REVIEWED,
                "manager_feedback": "Approved.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_cannot_review_report_outside_assigned_branch(self):
        other_branch = Branch.objects.create(
            organization=self.organization,
            name="Other Branch",
            code="OTHER",
        )

        other_employee = self.create_employee(
            "EMP004",
            "other-branch@example.com",
            None,
            other_branch,
        )

        report = self.create_report(employee=other_employee)
        report.status = DailyReport.Status.SUBMITTED
        report.submitted_at = timezone.now()
        report.save()

        manager_client, manager_user = self.create_manager_client(
            "restricted-manager@example.com"
        )

        response = manager_client.post(
            self.report_url(f"{report.id}/review/"),
            {
                "decision": DailyReport.Status.REVIEWED,
                "manager_feedback": "Approved.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)

        report.refresh_from_db()

        self.assertEqual(
            report.status,
            DailyReport.Status.SUBMITTED,
        )


    def test_review_history_survives_revision_and_resubmission(self):
        report = self.create_report()

        report.status = DailyReport.Status.SUBMITTED
        report.submitted_at = timezone.now()
        report.save()

        manager_client, manager_user = self.create_manager_client(
            "history-manager@example.com"
        )

        # First review: request revisions.
        first_review = manager_client.post(
            self.report_url(f"{report.id}/review/"),
            {
                "decision": DailyReport.Status.NEEDS_REVISION,
                "manager_feedback": "Please provide more details.",
            },
            format="json",
        )

        self.assertEqual(first_review.status_code, 200)

        report.refresh_from_db()

        self.assertEqual(
            report.reviews.count(),
            1,
        )

        # Employee updates the report.
        update_response = self.employee_client.patch(
            self.report_url(f"{report.id}/"),
            {
                "summary": "Updated report with additional details.",
                "achievements": "Completed all assigned work.",
            },
            format="json",
        )

        self.assertEqual(update_response.status_code, 200)

        # Employee resubmits the report.
        submit_response = self.employee_client.post(
            self.report_url(f"{report.id}/submit/")
        )

        self.assertEqual(submit_response.status_code, 200)

        # Second review: approve the report.
        second_review = manager_client.post(
            self.report_url(f"{report.id}/review/"),
            {
                "decision": DailyReport.Status.REVIEWED,
                "manager_feedback": "Updated report approved.",
            },
            format="json",
        )

        self.assertEqual(second_review.status_code, 200)

        report.refresh_from_db()

        reviews = report.reviews.order_by("reviewed_at")

        self.assertEqual(reviews.count(), 2)

        self.assertEqual(
            list(reviews.values_list("decision", flat=True)),
            [
                DailyReportReview.Decision.NEEDS_REVISION,
                DailyReportReview.Decision.APPROVED,
            ],
        )

        self.assertEqual(report.status, DailyReport.Status.REVIEWED)
        self.assertEqual(report.reviewed_by, manager_user)
