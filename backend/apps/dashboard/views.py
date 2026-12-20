from django.db.models import Count, Q
from django.utils import timezone

from apps.attendance.models import Attendance
from apps.tasks.models import TaskAssignment
from apps.daily_reports.models import DailyReport
from apps.organizations.models import Branch

from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.organizations.models import Membership
from apps.employees.models import Employee


class DashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get_membership(self, request):
        organization_id = request.query_params.get("organization_id")

        if not organization_id:
            raise serializers.ValidationError({
                "organization_id": "This field is required."
            })

        try:
            organization_id = serializers.UUIDField().run_validation(
                organization_id
            )
        except serializers.ValidationError:
            raise serializers.ValidationError({
                "organization_id": "Enter a valid organization ID."
            })

        membership = Membership.objects.filter(
            organization_id=organization_id,
            user=request.user,
            is_active=True,
        ).select_related("organization").first()

        if not membership:
            raise PermissionDenied(
                "You do not have access to this organization."
            )

        return membership

    def get_employee(self, membership):
        employee = Employee.objects.filter(
            organization=membership.organization,
            user=membership.user,
        ).first()

        if not employee:
            raise PermissionDenied(
                "Your employee profile was not found."
            )

        return employee

    def get(self, request):
        membership = self.get_membership(request)

        if membership.role in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            return self.get_owner_dashboard(membership)

        if membership.role == Membership.Role.MANAGER:
            return self.get_manager_dashboard(membership)

        if membership.role == Membership.Role.EMPLOYEE:
            return self.get_employee_dashboard(membership)

        raise PermissionDenied("Invalid organization role.")

    def get_owner_dashboard(self, membership):
        organization = membership.organization
        today = timezone.localdate()
        now = timezone.now()

        employees = Employee.objects.filter(
            organization=organization
        ).aggregate(
            total=Count("id"),
            active=Count(
                "id",
                filter=Q(status=Employee.Status.ACTIVE),
            ),
            inactive=Count(
                "id",
                filter=Q(status=Employee.Status.INACTIVE),
            ),
            on_leave=Count(
                "id",
                filter=Q(status=Employee.Status.ON_LEAVE),
            ),
        )

        branches = Branch.objects.filter(
            organization=organization
        ).aggregate(
            total=Count("id"),
            active=Count(
                "id",
                filter=Q(is_active=True),
            ),
        )

        attendance = Attendance.objects.filter(
            organization=organization,
            date=today,
        ).aggregate(
            total=Count("id"),
            present=Count(
                "id",
                filter=Q(status=Attendance.Status.PRESENT),
            ),
            late=Count(
                "id",
                filter=Q(status=Attendance.Status.LATE),
            ),
            absent=Count(
                "id",
                filter=Q(status=Attendance.Status.ABSENT),
            ),
            on_leave=Count(
                "id",
                filter=Q(status=Attendance.Status.ON_LEAVE),
            ),
        )

        assignments = TaskAssignment.objects.filter(
            task__organization=organization
        ).exclude(
            status=TaskAssignment.Status.CANCELLED
        ).aggregate(
            total=Count("id"),
            pending=Count(
                "id",
                filter=Q(status=TaskAssignment.Status.PENDING),
            ),
            in_progress=Count(
                "id",
                filter=Q(status=TaskAssignment.Status.IN_PROGRESS),
            ),
            completed=Count(
                "id",
                filter=Q(status=TaskAssignment.Status.COMPLETED),
            ),
            overdue=Count(
                "id",
                filter=(
                    Q(task__due_date__lt=now)
                    & ~Q(status=TaskAssignment.Status.COMPLETED)
                ),
            ),
        )

        reports = DailyReport.objects.filter(
            organization=organization,
            report_date=today,
        ).aggregate(
            total=Count("id"),
            submitted=Count(
                "id",
                filter=Q(status=DailyReport.Status.SUBMITTED),
            ),
            reviewed=Count(
                "id",
                filter=Q(status=DailyReport.Status.REVIEWED),
            ),
            needs_revision=Count(
                "id",
                filter=Q(status=DailyReport.Status.NEEDS_REVISION),
            ),
            draft=Count(
                "id",
                filter=Q(status=DailyReport.Status.DRAFT),
            ),
        )

        return Response({
            "role": membership.role,
            "organization": organization.name,
            "date": today,
            "employees": employees,
            "branches": branches,
            "attendance_today": attendance,
            "tasks": assignments,
            "daily_reports_today": reports,
        })

    def get_manager_dashboard(self, membership):
        organization = membership.organization
        today = timezone.localdate()
        now = timezone.now()

        branch_ids = membership.branches.filter(
            organization=organization,
            is_active=True,
        ).values_list("id", flat=True)

        employees = Employee.objects.filter(
            organization=organization,
            branch_id__in=branch_ids,
        )

        attendance = Attendance.objects.filter(
            organization=organization,
            employee__in=employees,
            date=today,
        )

        assignments = TaskAssignment.objects.filter(
            task__organization=organization,
            employee__in=employees,
        ).exclude(
            status=TaskAssignment.Status.CANCELLED
        )

        reports = DailyReport.objects.filter(
            organization=organization,
            employee__in=employees,
            report_date=today,
        )

        team = employees.aggregate(
            total_employees=Count("id"),
            active_employees=Count(
                "id",
                filter=Q(status=Employee.Status.ACTIVE),
            ),
        )

        attendance_stats = attendance.aggregate(
            total=Count("id"),
            present=Count(
                "id",
                filter=Q(status=Attendance.Status.PRESENT),
            ),
            late=Count(
                "id",
                filter=Q(status=Attendance.Status.LATE),
            ),
            absent=Count(
                "id",
                filter=Q(status=Attendance.Status.ABSENT),
            ),
            on_leave=Count(
                "id",
                filter=Q(status=Attendance.Status.ON_LEAVE),
            ),
        )

        task_stats = assignments.aggregate(
            total=Count("id"),
            pending=Count(
                "id",
                filter=Q(status=TaskAssignment.Status.PENDING),
            ),
            in_progress=Count(
                "id",
                filter=Q(status=TaskAssignment.Status.IN_PROGRESS),
            ),
            completed=Count(
                "id",
                filter=Q(status=TaskAssignment.Status.COMPLETED),
            ),
            overdue=Count(
                "id",
                filter=(
                    Q(task__due_date__lt=now)
                    & ~Q(status=TaskAssignment.Status.COMPLETED)
                ),
            ),
        )

        report_stats = reports.aggregate(
            total=Count("id"),
            awaiting_review=Count(
                "id",
                filter=Q(status=DailyReport.Status.SUBMITTED),
            ),
            reviewed=Count(
                "id",
                filter=Q(status=DailyReport.Status.REVIEWED),
            ),
            needs_revision=Count(
                "id",
                filter=Q(status=DailyReport.Status.NEEDS_REVISION),
            ),
        )

        return Response({
            "role": membership.role,
            "organization": organization.name,
            "date": today,
            "team": team,
            "attendance_today": attendance_stats,
            "tasks": task_stats,
            "daily_reports_today": report_stats,
        })

    def get_employee_dashboard(self, membership):
        employee = self.get_employee(membership)
        organization = membership.organization
        today = timezone.localdate()
        now = timezone.now()

        attendance = Attendance.objects.filter(
            organization=organization,
            employee=employee,
        )

        assignments = TaskAssignment.objects.filter(
            task__organization=organization,
            employee=employee,
        ).exclude(
            status=TaskAssignment.Status.CANCELLED
        )

        upcoming_tasks = assignments.filter(
            task__due_date__gte=now,
            task__due_date__isnull=False,
        ).exclude(
            status=TaskAssignment.Status.COMPLETED
        ).select_related("task").order_by(
            "task__due_date"
        )[:5]

        reports = DailyReport.objects.filter(
            organization=organization,
            employee=employee,
        )

        today_report = reports.filter(
            report_date=today
        ).first()

        attendance_stats = attendance.aggregate(
            total_records=Count("id"),
            present=Count(
                "id",
                filter=Q(status=Attendance.Status.PRESENT),
            ),
            late=Count(
                "id",
                filter=Q(status=Attendance.Status.LATE),
            ),
            absent=Count(
                "id",
                filter=Q(status=Attendance.Status.ABSENT),
            ),
        )

        today_attendance = attendance.filter(
            date=today
        ).values(
            "status",
            "clock_in",
            "clock_out",
        ).first()

        task_stats = assignments.aggregate(
            total=Count("id"),
            pending=Count(
                "id",
                filter=Q(status=TaskAssignment.Status.PENDING),
            ),
            in_progress=Count(
                "id",
                filter=Q(status=TaskAssignment.Status.IN_PROGRESS),
            ),
            completed=Count(
                "id",
                filter=Q(status=TaskAssignment.Status.COMPLETED),
            ),
        )

        report_stats = reports.aggregate(
            total=Count("id"),
            draft=Count(
                "id",
                filter=Q(status=DailyReport.Status.DRAFT),
            ),
            submitted=Count(
                "id",
                filter=Q(status=DailyReport.Status.SUBMITTED),
            ),
            reviewed=Count(
                "id",
                filter=Q(status=DailyReport.Status.REVIEWED),
            ),
            needs_revision=Count(
                "id",
                filter=Q(status=DailyReport.Status.NEEDS_REVISION),
            ),
        )

        return Response({
            "role": membership.role,
            "organization": organization.name,
            "employee": {
                "id": str(employee.id),
                "employee_id": employee.employee_id,
                "name": f"{employee.first_name} {employee.last_name}",
                "branch": employee.branch.name if employee.branch else None,
                "department": employee.department.name if employee.department else None,
            },
            "attendance": {
                **attendance_stats,
                "today": today_attendance,
            },
            "tasks": {
                **task_stats,
                "upcoming": [
                    {
                        "id": str(assignment.id),
                        "title": assignment.task.title,
                        "due_date": assignment.task.due_date,
                        "priority": assignment.task.priority,
                        "progress": assignment.progress,
                        "status": assignment.status,
                    }
                    for assignment in upcoming_tasks
                ],
            },
            "daily_reports": {
                **report_stats,
                "today": (
                    {
                        "id": str(today_report.id),
                        "status": today_report.status,
                        "hours_worked": today_report.hours_worked,
                    }
                    if today_report else None
                ),
            },
        })