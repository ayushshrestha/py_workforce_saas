
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from datetime import timedelta

from rest_framework.test import APIClient

from apps.organizations.models import (
    Branch,
    Membership,
    Organization,
)
from apps.employees.models import Employee

from .models import Task, TaskAssignment


User = get_user_model()


class TaskAPITests(TestCase):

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

        self.other_branch = Branch.objects.create(
            organization=self.organization,
            name="Second Branch",
            code="SECOND",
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
            employee_id="EMP001",
            email="employee@example.com",
            user=self.employee_user,
            branch=self.branch,
        )

        self.other_employee = self.create_employee(
            employee_id="EMP002",
            email="other@example.com",
            branch=self.other_branch,
        )

        self.owner_client = APIClient()
        self.owner_client.force_authenticate(user=self.owner)

        self.employee_client = APIClient()
        self.employee_client.force_authenticate(
            user=self.employee_user
        )

        self.organization_id = self.organization.id

    def create_employee(
        self,
        employee_id,
        email,
        user=None,
        branch=None,
        status=Employee.Status.ACTIVE,
    ):
        return Employee.objects.create(
            organization=self.organization,
            branch=branch,
            user=user,
            employee_id=employee_id,
            first_name=employee_id,
            last_name="Test",
            email=email,
            joining_date=timezone.localdate(),
            status=status,
        )

    def task_url(self):
        return (
            f"/api/tasks/?organization_id="
            f"{self.organization_id}"
        )

    def create_task(self, title="Test Task"):
        return Task.objects.create(
            organization=self.organization,
            created_by=self.owner,
            title=title,
            assignment_type=Task.AssignmentType.EMPLOYEE,
        )

    def test_task_list_uses_default_page_size(self):
        for index in range(25):
            self.create_task(title=f"Pagination Task {index}")

        response = self.owner_client.get(self.task_url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 25)
        self.assertEqual(len(response.data["results"]), 20)

    def test_task_list_supports_custom_page_size(self):
        for index in range(25):
            self.create_task(title=f"Pagination Task {index}")

        response = self.owner_client.get(
            self.task_url() + "&page_size=5"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 25)
        self.assertEqual(len(response.data["results"]), 5)

    def test_task_list_enforces_maximum_page_size(self):
        for index in range(105):
            self.create_task(title=f"Pagination Task {index}")

        response = self.owner_client.get(
            self.task_url() + "&page_size=150"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 105)
        self.assertEqual(len(response.data["results"]), 100)

    def test_owner_can_create_individual_task(self):
        response = self.owner_client.post(
            self.task_url(),
            {
                "title": "Prepare sales report",
                "description": "Prepare weekly report.",
                "assignment_type": "employee",
                "employee_ids": [str(self.employee.id)],
                "priority": "high",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        task = Task.objects.get(title="Prepare sales report")

        self.assertEqual(
            task.organization,
            self.organization,
        )

        self.assertEqual(task.created_by, self.owner)

        self.assertTrue(
            TaskAssignment.objects.filter(
                task=task,
                employee=self.employee,
            ).exists()
        )

    def test_owner_can_create_branch_task(self):
        third_employee = self.create_employee(
            employee_id="EMP003",
            email="third@example.com",
            branch=self.branch,
        )

        response = self.owner_client.post(
            self.task_url(),
            {
                "title": "Complete branch stock audit",
                "assignment_type": "branch",
                "branch": str(self.branch.id),
                "priority": "medium",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        task = Task.objects.get(
            title="Complete branch stock audit"
        )

        assignments = TaskAssignment.objects.filter(
            task=task
        )

        self.assertEqual(assignments.count(), 2)

        self.assertSetEqual(
            set(assignments.values_list("employee_id", flat=True)),
            {self.employee.id, third_employee.id},
        )

    def test_branch_task_excludes_inactive_employees(self):
        inactive_employee = self.create_employee(
            employee_id="EMP004",
            email="inactive@example.com",
            branch=self.branch,
            status=Employee.Status.INACTIVE,
        )

        response = self.owner_client.post(
            self.task_url(),
            {
                "title": "Branch maintenance",
                "assignment_type": "branch",
                "branch": str(self.branch.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        task = Task.objects.get(title="Branch maintenance")

        self.assertFalse(
            TaskAssignment.objects.filter(
                task=task,
                employee=inactive_employee,
            ).exists()
        )

    def test_employee_cannot_create_tasks(self):
        response = self.employee_client.post(
            self.task_url(),
            {
                "title": "Unauthorized task",
                "assignment_type": "employee",
                "employee_ids": [str(self.employee.id)],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_sees_only_assigned_tasks(self):
        assigned_task = self.create_task("My assigned task")

        TaskAssignment.objects.create(
            task=assigned_task,
            employee=self.employee,
        )

        other_task = self.create_task("Other employee task")

        TaskAssignment.objects.create(
            task=other_task,
            employee=self.other_employee,
        )

        response = self.employee_client.get(self.task_url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(assigned_task.id),
        )

    def test_employee_cannot_view_other_organization_tasks(self):
        other_user = User.objects.create_user(
            email="unauthorized@example.com",
            password="StrongPassword123!",
        )

        other_organization = Organization.objects.create(
            name="Other Organization",
            slug="other-organization",
        )

        other_task = Task.objects.create(
            organization=other_organization,
            created_by=other_user,
            title="Private task",
            assignment_type=Task.AssignmentType.EMPLOYEE,
        )

        self.employee_client.get(self.task_url())

        response = self.employee_client.get(self.task_url())

        self.assertEqual(response.status_code, 200)

        returned_ids = {
            str(item["id"]) for item in response.data["results"]
        }

        self.assertNotIn(str(other_task.id), returned_ids)

    def test_manager_can_create_task_in_assigned_branch(self):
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

        manager_client = APIClient()
        manager_client.force_authenticate(user=manager_user)

        response = manager_client.post(
            self.task_url(),
            {
                "title": "Manager branch task",
                "assignment_type": "employee",
                "employee_ids": [str(self.employee.id)],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

    def test_manager_cannot_assign_employee_from_unassigned_branch(self):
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

        manager_client = APIClient()
        manager_client.force_authenticate(user=manager_user)

        response = manager_client.post(
            self.task_url(),
            {
                "title": "Invalid branch task",
                "assignment_type": "employee",
                "employee_ids": [str(self.other_employee.id)],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_task_requires_organization_id(self):
        response = self.owner_client.get("/api/tasks/")

        self.assertEqual(response.status_code, 400)

    def test_user_without_membership_cannot_view_tasks(self):
        unauthorized_user = User.objects.create_user(
            email="noaccess@example.com",
            password="StrongPassword123!",
        )

        client = APIClient()
        client.force_authenticate(user=unauthorized_user)

        response = client.get(self.task_url())

        self.assertEqual(response.status_code, 403)



    def test_employee_can_view_assigned_task_detail(self):
        task = self.create_task("My task")

        TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
        )

        response = self.employee_client.get(
            f"/api/tasks/{task.id}/?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(str(response.data["id"]), str(task.id))
        self.assertEqual(len(response.data["assignments"]), 1)

    def test_employee_cannot_view_unassigned_task_detail(self):
        task = self.create_task("Other employee task")

        TaskAssignment.objects.create(
            task=task,
            employee=self.other_employee,
        )

        response = self.employee_client.get(
            f"/api/tasks/{task.id}/?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)

    def test_employee_cannot_edit_task_details(self):
        task = self.create_task("Original title")

        TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
        )

        response = self.employee_client.patch(
            f"/api/tasks/{task.id}/?organization_id={self.organization_id}",
            {"title": "Modified title"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_owner_can_edit_task_details(self):
        task = self.create_task("Original title")

        response = self.owner_client.patch(
            f"/api/tasks/{task.id}/?organization_id={self.organization_id}",
            {"title": "Updated title"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        task.refresh_from_db()

        self.assertEqual(task.title, "Updated title")

    def test_employee_can_update_own_progress(self):
        task = self.create_task("My progress task")

        assignment = TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
        )

        response = self.employee_client.patch(
            f"/api/tasks/assignments/{assignment.id}/progress/"
            f"?organization_id={self.organization_id}",
            {
                "status": TaskAssignment.Status.IN_PROGRESS,
                "progress": 50,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["progress"], 50)

        assignment.refresh_from_db()

        self.assertEqual(assignment.progress, 50)

    def test_employee_cannot_update_another_employee_progress(self):
        task = self.create_task("Other employee task")

        assignment = TaskAssignment.objects.create(
            task=task,
            employee=self.other_employee,
        )

        response = self.employee_client.patch(
            f"/api/tasks/assignments/{assignment.id}/progress/"
            f"?organization_id={self.organization_id}",
            {
                "status": TaskAssignment.Status.IN_PROGRESS,
                "progress": 50,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_can_complete_own_task(self):
        task = self.create_task("Completion test")

        assignment = TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
        )

        response = self.employee_client.patch(
            f"/api/tasks/assignments/{assignment.id}/progress/"
            f"?organization_id={self.organization_id}",
            {
                "status": TaskAssignment.Status.COMPLETED,
                "completion_notes": "Work completed successfully.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        assignment.refresh_from_db()

        self.assertEqual(
            assignment.status,
            TaskAssignment.Status.COMPLETED,
        )
        self.assertEqual(assignment.progress, 100)
        self.assertIsNotNone(assignment.completed_at)



    def test_owner_can_delete_task(self):
        task = self.create_task("Task to delete")

        response = self.owner_client.delete(
            f"/api/tasks/{task.id}/?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            Task.objects.filter(id=task.id).exists()
        )

    def test_employee_cannot_delete_assigned_task(self):
        task = self.create_task("Protected task")

        TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
        )

        response = self.employee_client.delete(
            f"/api/tasks/{task.id}/?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            Task.objects.filter(id=task.id).exists()
        )

    def test_employee_cannot_cancel_own_assignment(self):
        task = self.create_task("Task cancellation test")

        assignment = TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
        )

        response = self.employee_client.patch(
            f"/api/tasks/assignments/{assignment.id}/progress/"
            f"?organization_id={self.organization_id}",
            {"status": TaskAssignment.Status.CANCELLED},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        assignment.refresh_from_db()

        self.assertEqual(
            assignment.status,
            TaskAssignment.Status.PENDING,
        )

    def test_manager_can_delete_task_in_assigned_branch(self):
        manager_user = User.objects.create_user(
            email="delete-manager@example.com",
            password="StrongPassword123!",
        )

        membership = Membership.objects.create(
            organization=self.organization,
            user=manager_user,
            role=Membership.Role.MANAGER,
        )

        membership.branches.add(self.branch)

        manager_client = APIClient()
        manager_client.force_authenticate(user=manager_user)

        task = self.create_task("Manager branch task")

        TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
        )

        response = manager_client.delete(
            f"/api/tasks/{task.id}/?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            Task.objects.filter(id=task.id).exists()
        )

    def test_manager_cannot_delete_task_outside_assigned_branch(self):
        manager_user = User.objects.create_user(
            email="restricted-manager@example.com",
            password="StrongPassword123!",
        )

        membership = Membership.objects.create(
            organization=self.organization,
            user=manager_user,
            role=Membership.Role.MANAGER,
        )

        membership.branches.add(self.branch)

        manager_client = APIClient()
        manager_client.force_authenticate(user=manager_user)

        task = self.create_task("Other branch task")

        TaskAssignment.objects.create(
            task=task,
            employee=self.other_employee,
        )

        response = manager_client.delete(
            f"/api/tasks/{task.id}/?organization_id={self.organization_id}"
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(
            Task.objects.filter(id=task.id).exists()
        )


    def test_owner_can_filter_tasks_by_priority(self):
        high_task = self.create_task("High priority task")
        high_task.priority = Task.Priority.HIGH
        high_task.save()

        low_task = self.create_task("Low priority task")
        low_task.priority = Task.Priority.LOW
        low_task.save()

        TaskAssignment.objects.create(
            task=high_task,
            employee=self.employee,
        )

        TaskAssignment.objects.create(
            task=low_task,
            employee=self.other_employee,
        )

        response = self.owner_client.get(
            self.task_url() + "&priority=high"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(high_task.id),
        )

    def test_owner_can_filter_tasks_by_status(self):
        in_progress_task = self.create_task("In progress task")
        pending_task = self.create_task("Pending task")

        TaskAssignment.objects.create(
            task=in_progress_task,
            employee=self.employee,
            status=TaskAssignment.Status.IN_PROGRESS,
            progress=50,
        )

        TaskAssignment.objects.create(
            task=pending_task,
            employee=self.other_employee,
        )

        response = self.owner_client.get(
            self.task_url() + "&status=in_progress"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(in_progress_task.id),
        )

    def test_owner_can_filter_tasks_by_branch(self):
        branch_task = self.create_task("Main branch task")
        other_branch_task = self.create_task("Other branch task")

        TaskAssignment.objects.create(
            task=branch_task,
            employee=self.employee,
        )

        TaskAssignment.objects.create(
            task=other_branch_task,
            employee=self.other_employee,
        )

        response = self.owner_client.get(
            self.task_url() + f"&branch={self.branch.id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(branch_task.id),
        )

    def test_owner_can_filter_overdue_tasks(self):
        overdue_task = self.create_task("Overdue pending task")
        overdue_task.due_date = timezone.now() - timedelta(days=2)
        overdue_task.save()

        completed_task = self.create_task("Completed overdue task")
        completed_task.due_date = timezone.now() - timedelta(days=1)
        completed_task.save()

        future_task = self.create_task("Future task")
        future_task.due_date = timezone.now() + timedelta(days=5)
        future_task.save()

        TaskAssignment.objects.create(
            task=overdue_task,
            employee=self.employee,
            status=TaskAssignment.Status.PENDING,
        )

        TaskAssignment.objects.create(
            task=completed_task,
            employee=self.other_employee,
            status=TaskAssignment.Status.COMPLETED,
            progress=100,
        )

        TaskAssignment.objects.create(
            task=future_task,
            employee=self.employee,
        )

        response = self.owner_client.get(
            self.task_url() + "&overdue=true"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(overdue_task.id),
        )

    def test_owner_can_filter_tasks_by_due_date_range(self):
        inside_range = self.create_task("Inside date range")
        inside_range.due_date = timezone.now() + timedelta(days=5)
        inside_range.save()

        outside_range = self.create_task("Outside date range")
        outside_range.due_date = timezone.now() + timedelta(days=10)
        outside_range.save()

        start_date = timezone.localdate().isoformat()
        end_date = (
            timezone.localdate() + timedelta(days=7)
        ).isoformat()

        response = self.owner_client.get(
            self.task_url()
            + f"&due_from={start_date}&due_to={end_date}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            str(response.data["results"][0]["id"]),
            str(inside_range.id),
        )

    def test_invalid_status_filter_returns_error(self):
        response = self.owner_client.get(
            self.task_url() + "&status=invalid"
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_overdue_filter_returns_error(self):
        response = self.owner_client.get(
            self.task_url() + "&overdue=maybe"
        )

        self.assertEqual(response.status_code, 400)


    def test_employee_cannot_filter_another_employee(self):
        response = self.employee_client.get(
            self.task_url()
            + f"&employee={self.other_employee.id}"
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_cannot_filter_another_branch(self):
        response = self.employee_client.get(
            self.task_url()
            + f"&branch={self.other_branch.id}"
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_status_filter_only_checks_own_assignment(self):
        task = self.create_task("Shared task")

        TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
            status=TaskAssignment.Status.PENDING,
            progress=0,
        )

        TaskAssignment.objects.create(
            task=task,
            employee=self.other_employee,
            status=TaskAssignment.Status.IN_PROGRESS,
            progress=50,
        )

        response = self.employee_client.get(
            self.task_url() + "&status=in_progress"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 0)

    def test_manager_cannot_filter_unassigned_branch(self):
        manager_user = User.objects.create_user(
            email="filter-manager@example.com",
            password="StrongPassword123!",
        )

        membership = Membership.objects.create(
            organization=self.organization,
            user=manager_user,
            role=Membership.Role.MANAGER,
        )

        membership.branches.add(self.branch)

        manager_client = APIClient()
        manager_client.force_authenticate(user=manager_user)

        response = manager_client.get(
            self.task_url() + f"&branch={self.other_branch.id}"
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_status_filter_respects_assigned_branches(self):
        manager_user = User.objects.create_user(
            email="filter-manager2@example.com",
            password="StrongPassword123!",
        )

        membership = Membership.objects.create(
            organization=self.organization,
            user=manager_user,
            role=Membership.Role.MANAGER,
        )

        membership.branches.add(self.branch)

        task = self.create_task("Branch permission filter test")

        TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
            status=TaskAssignment.Status.PENDING,
        )

        TaskAssignment.objects.create(
            task=task,
            employee=self.other_employee,
            status=TaskAssignment.Status.IN_PROGRESS,
            progress=50,
        )

        manager_client = APIClient()
        manager_client.force_authenticate(user=manager_user)

        response = manager_client.get(
            self.task_url() + "&status=in_progress"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 0)

    def test_owner_cannot_assign_task_to_foreign_organization_employee(self):
        foreign_owner = User.objects.create_user(
            email="foreign-owner@example.com",
            password="StrongPassword123!",
        )

        foreign_organization = Organization.objects.create(
            name="Foreign Organization",
            slug="foreign-organization",
            created_by=foreign_owner,
        )

        foreign_employee = Employee.objects.create(
            organization=foreign_organization,
            employee_id="FOREIGN001",
            first_name="Foreign",
            last_name="Employee",
            email="foreign-employee@example.com",
            joining_date=timezone.localdate(),
        )

        response = self.owner_client.post(
            self.task_url(),
            {
                "title": "Cross-organization task",
                "assignment_type": "employee",
                "employee_ids": [str(foreign_employee.id)],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("employee_ids", response.data)


    def test_owner_cannot_create_branch_task_for_foreign_organization_branch(self):
        foreign_owner = User.objects.create_user(
            email="foreign-branch-owner@example.com",
            password="StrongPassword123!",
        )

        foreign_organization = Organization.objects.create(
            name="Foreign Branch Organization",
            slug="foreign-branch-organization",
            created_by=foreign_owner,
        )

        foreign_branch = Branch.objects.create(
            organization=foreign_organization,
            name="Foreign Branch",
            code="FOREIGN",
        )

        response = self.owner_client.post(
            self.task_url(),
            {
                "title": "Cross-organization branch task",
                "assignment_type": "branch",
                "branch": str(foreign_branch.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("branch", response.data)

    def test_manager_cannot_create_branch_task_for_unassigned_branch(self):
        manager_user = User.objects.create_user(
            email="branch-task-manager@example.com",
            password="StrongPassword123!",
        )

        membership = Membership.objects.create(
            organization=self.organization,
            user=manager_user,
            role=Membership.Role.MANAGER,
        )

        membership.branches.add(self.branch)

        manager_client = APIClient()
        manager_client.force_authenticate(user=manager_user)

        response = manager_client.post(
            self.task_url(),
            {
                "title": "Unauthorized branch task",
                "assignment_type": "branch",
                "branch": str(self.other_branch.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("branch", response.data)

    def test_employee_cannot_update_foreign_organization_assignment(self):
        foreign_owner = User.objects.create_user(
            email="foreign-task-owner@example.com",
            password="StrongPassword123!",
        )

        foreign_organization = Organization.objects.create(
            name="Foreign Task Organization",
            slug="foreign-task-organization",
            created_by=foreign_owner,
        )

        foreign_employee = Employee.objects.create(
            organization=foreign_organization,
            employee_id="FOREIGN002",
            first_name="Foreign",
            last_name="Employee",
            email="foreign-task-employee@example.com",
            joining_date=timezone.localdate(),
        )

        foreign_task = Task.objects.create(
            organization=foreign_organization,
            created_by=foreign_owner,
            title="Foreign task",
        )

        assignment = TaskAssignment.objects.create(
            task=foreign_task,
            employee=foreign_employee,
        )

        response = self.employee_client.patch(
            f"/api/tasks/assignments/{assignment.id}/progress/"
            f"?organization_id={self.organization_id}",
            {
                "status": TaskAssignment.Status.IN_PROGRESS,
                "progress": 50,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)

        assignment.refresh_from_db()
        self.assertEqual(assignment.progress, 0)