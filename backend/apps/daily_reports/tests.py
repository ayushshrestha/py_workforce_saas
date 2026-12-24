from urllib.parse import urlencode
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


class DailyReportTestMixin:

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

    def report_url(self, path="", **query_params):
        params = {
            "organization_id": self.organization_id,
            **query_params,
        }

        return (
            f"/api/daily-reports/{path}"
            f"?{urlencode(params)}"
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


class DailyReportAPITests(DailyReportTestMixin, TestCase):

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

    def test_employee_cannot_link_foreign_organization_task(self):
        foreign_organization = Organization.objects.create(
            name="Foreign Organization",
            slug="foreign-organization",
            created_by=self.owner,
        )

        foreign_task = Task.objects.create(
            organization=foreign_organization,
            created_by=self.owner,
            title="Foreign task",
            assignment_type=Task.AssignmentType.EMPLOYEE,
        )

        foreign_assignment = TaskAssignment.objects.create(
            task=foreign_task,
            employee=self.employee,
        )

        response = self.employee_client.post(
            self.report_url(),
            {
                "report_date": timezone.localdate().isoformat(),
                "summary": "Attempted foreign task report.",
                "hours_worked": "8.00",
                "task_entries": [
                    {
                        "task_assignment": str(foreign_assignment.id),
                        "work_summary": "Foreign task work.",
                        "hours_spent": "2.00",
                    }
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            DailyReport.objects.filter(
                employee=self.employee,
            ).exists()
        )

    def test_employee_cannot_access_foreign_organization_report(self):
        foreign_organization = Organization.objects.create(
            name="Foreign Organization",
            slug="foreign-organization",
            created_by=self.owner,
        )

        foreign_branch = Branch.objects.create(
            organization=foreign_organization,
            name="Foreign Branch",
            code="FOREIGN",
        )

        foreign_employee = Employee.objects.create(
            organization=foreign_organization,
            branch=foreign_branch,
            employee_id="FOREIGN001",
            first_name="Foreign",
            last_name="Employee",
            email="foreign@example.com",
            joining_date=timezone.localdate(),
            status=Employee.Status.ACTIVE,
        )

        foreign_report = DailyReport.objects.create(
            organization=foreign_organization,
            employee=foreign_employee,
            summary="Foreign organization report.",
            hours_worked=8,
        )

        response = self.employee_client.get(
            self.report_url(f"{foreign_report.id}/")
        )

        self.assertEqual(response.status_code, 404)

    def test_manager_cannot_review_foreign_organization_report(self):
        foreign_organization = Organization.objects.create(
            name="Foreign Organization",
            slug="foreign-organization",
            created_by=self.owner,
        )

        foreign_branch = Branch.objects.create(
            organization=foreign_organization,
            name="Foreign Branch",
            code="FOREIGN",
        )

        foreign_employee = Employee.objects.create(
            organization=foreign_organization,
            branch=foreign_branch,
            employee_id="FOREIGN001",
            first_name="Foreign",
            last_name="Employee",
            email="foreign@example.com",
            joining_date=timezone.localdate(),
            status=Employee.Status.ACTIVE,
        )

        foreign_report = DailyReport.objects.create(
            organization=foreign_organization,
            employee=foreign_employee,
            summary="Foreign organization report.",
            hours_worked=8,
            status=DailyReport.Status.SUBMITTED,
            submitted_at=timezone.now(),
        )

        manager_client, manager_user = self.create_manager_client()

        response = manager_client.post(
            self.report_url(f"{foreign_report.id}/review/"),
            {
                "decision": DailyReport.Status.REVIEWED,
                "manager_feedback": "Approved.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)

        foreign_report.refresh_from_db()

        self.assertEqual(
            foreign_report.status,
            DailyReport.Status.SUBMITTED,
        )
        self.assertIsNone(foreign_report.reviewed_by)
        self.assertEqual(foreign_report.reviews.count(), 0)

    def test_inactive_membership_cannot_access_daily_reports(self):
        membership = Membership.objects.get(
            organization=self.organization,
            user=self.employee_user,
        )
        membership.is_active = False
        membership.save(update_fields=["is_active"])

        response = self.employee_client.get(
            self.report_url()
        )

        self.assertEqual(response.status_code, 403)

    def test_owner_cannot_create_report_for_another_employee(self):
        response = self.owner_client.post(
            self.report_url(),
            {
                "employee": str(self.other_employee.id),
                "report_date": timezone.localdate().isoformat(),
                "summary": "Attempted report for another employee.",
                "hours_worked": "8.00",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.assertFalse(
            DailyReport.objects.filter(
                employee=self.other_employee,
            ).exists()
        )


class DailyReportFilterTests(DailyReportTestMixin, TestCase):

    def setUp(self):
        super().setUp()

        today = timezone.localdate()

        self.report_today = self.create_report(
            employee=self.employee,
            report_date=today,
        )

        self.report_yesterday = self.create_report(
            employee=self.other_employee,
            report_date=today - timezone.timedelta(days=1),
        )

        self.report_old = self.create_report(
            employee=self.employee,
            report_date=today - timezone.timedelta(days=5),
        )

        self.report_yesterday.status = DailyReport.Status.SUBMITTED
        self.report_yesterday.save()

        self.report_old.status = DailyReport.Status.NEEDS_REVISION
        self.report_old.save()

    def test_owner_can_filter_reports_by_employee(self):
        response = self.owner_client.get(
            self.report_url(
                employee=str(self.employee.id),
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)

        employee_ids = {
            str(item["employee"])
            for item in response.data["results"]
        }

        self.assertEqual(
            employee_ids,
            {str(self.employee.id)},
        )

    def test_owner_can_filter_reports_by_status(self):
        response = self.owner_client.get(
            self.report_url(status=DailyReport.Status.SUBMITTED)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)

        self.assertEqual(
            response.data["results"][0]["status"],
            DailyReport.Status.SUBMITTED,
        )

    def test_invalid_report_status_returns_400(self):
        response = self.owner_client.get(
            self.report_url(status="invalid")
        )

        self.assertEqual(response.status_code, 400)


    def test_owner_can_filter_reports_by_branch(self):
        response = self.owner_client.get(
            self.report_url(branch=str(self.branch.id))
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 3)

    def test_employee_cannot_filter_reports_by_branch(self):
        response = self.employee_client.get(
            self.report_url(branch=str(self.branch.id))
        )

        self.assertEqual(response.status_code, 403)

    def test_invalid_branch_returns_400(self):
        response = self.owner_client.get(
            self.report_url(
                branch="00000000-0000-0000-0000-000000000000"
            )
        )

        self.assertEqual(response.status_code, 400)

    def test_manager_can_filter_reports_by_assigned_branch(self):
        manager_client, manager_user = self.create_manager_client()

        response = manager_client.get(
            self.report_url(branch=str(self.branch.id))
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 3)

    def test_manager_cannot_filter_reports_by_unassigned_branch(self):
        other_branch = Branch.objects.create(
            organization=self.organization,
            name="Other Branch",
            code="OTHER",
        )

        manager_client, manager_user = self.create_manager_client()

        response = manager_client.get(
            self.report_url(branch=str(other_branch.id))
        )

        self.assertEqual(response.status_code, 403)

    def test_owner_can_filter_reports_by_date_from(self):
        today = timezone.localdate()

        response = self.owner_client.get(
            self.report_url(date_from=today.isoformat())
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)

    def test_owner_can_filter_reports_by_date_to(self):
        today = timezone.localdate()

        response = self.owner_client.get(
            self.report_url(
                date_to=(today - timezone.timedelta(days=1)).isoformat()
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)

    def test_owner_can_filter_reports_by_date_range(self):
        today = timezone.localdate()

        response = self.owner_client.get(
            self.report_url(
                date_from=(today - timezone.timedelta(days=1)).isoformat(),
                date_to=today.isoformat(),
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)

    def test_invalid_date_from_returns_400(self):
        response = self.owner_client.get(
            self.report_url(date_from="invalid-date")
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_date_to_returns_400(self):
        response = self.owner_client.get(
            self.report_url(date_to="2026-99-99")
        )

        self.assertEqual(response.status_code, 400)

    def test_reversed_date_range_returns_400(self):
        today = timezone.localdate()

        response = self.owner_client.get(
            self.report_url(
                date_from=(today + timezone.timedelta(days=2)).isoformat(),
                date_to=today.isoformat(),
            )
        )

        self.assertEqual(response.status_code, 400)
