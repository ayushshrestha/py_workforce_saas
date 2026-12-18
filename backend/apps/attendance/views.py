from datetime import date

from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from rest_framework import generics, serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.employees.models import Employee
from apps.organizations.models import Membership, Branch

from .models import Attendance
from .serializers import AttendanceSerializer


class AttendanceBaseView:

    def get_membership(self):
        organization_id = self.request.query_params.get("organization_id")

        if not organization_id:
            raise ValidationError({
                "organization_id": "This parameter is required."
            })

        membership = Membership.objects.filter(
            organization_id=organization_id,
            user=self.request.user,
            is_active=True,
        ).select_related("organization").first()

        if not membership:
            raise PermissionDenied(
                "You do not have access to this organization."
            )

        return membership


class AttendanceListCreateView(AttendanceBaseView, generics.ListCreateAPIView):
    serializer_class = AttendanceSerializer
    permission_classes = [IsAuthenticated]
    def get_queryset(self):
        membership = self.get_membership()

        queryset = Attendance.objects.filter(
            organization=membership.organization
        ).select_related(
            "employee",
            "employee__branch",
        )

        # Role-based restrictions.
        if membership.role == Membership.Role.EMPLOYEE:
            employee = Employee.objects.filter(
                user=self.request.user,
                organization=membership.organization,
            ).first()

            if not employee:
                raise PermissionDenied(
                    "No employee profile is linked to this account."
                )

            queryset = queryset.filter(employee=employee)

        elif membership.role == Membership.Role.MANAGER:
            queryset = queryset.filter(
                employee__branch__in=membership.branches.all()
            )

        # Employee filter.
        employee_id = self.request.query_params.get("employee")

        if employee_id:
            employee_id = serializers.UUIDField().run_validation(
                employee_id
            )

            employee = Employee.objects.filter(
                id=employee_id,
                organization=membership.organization,
            ).first()

            if not employee:
                raise ValidationError({
                    "employee": "Invalid employee for this organization."
                })

            queryset = queryset.filter(employee=employee)

        # Branch filter.
        branch_id = self.request.query_params.get("branch")

        if branch_id:
            branch_id = serializers.UUIDField().run_validation(
                branch_id
            )

            branch = Branch.objects.filter(
                id=branch_id,
                organization=membership.organization,
            ).first()

            if not branch:
                raise ValidationError({
                    "branch": "Invalid branch for this organization."
                })

            if membership.role == Membership.Role.EMPLOYEE:
                raise PermissionDenied(
                    "You cannot filter attendance by branch."
                )

            if membership.role == Membership.Role.MANAGER:
                if not membership.branches.filter(id=branch.id).exists():
                    raise PermissionDenied(
                        "You cannot access attendance in this branch."
                    )

            queryset = queryset.filter(employee__branch=branch)

        # Status filter.
        status_value = self.request.query_params.get("status")

        if status_value:
            if status_value not in Attendance.Status.values:
                raise ValidationError({
                    "status": "Invalid attendance status."
                })

            queryset = queryset.filter(status=status_value)

        # Date range filters.
        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")

        if date_from:
            date_from = parse_date(date_from)

            if not date_from:
                raise ValidationError({
                    "date_from": "Provide a valid date (YYYY-MM-DD)."
                })

            queryset = queryset.filter(date__gte=date_from)

        if date_to:
            date_to = parse_date(date_to)

            if not date_to:
                raise ValidationError({
                    "date_to": "Provide a valid date (YYYY-MM-DD)."
                })

            queryset = queryset.filter(date__lte=date_to)

        if date_from and date_to and date_from > date_to:
            raise ValidationError({
                "date": "Start date cannot be after end date."
            })

        return queryset.order_by("-date")


    def perform_create(self, serializer):
        membership = self.get_membership()

        allowed_roles = [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
            Membership.Role.MANAGER,
        ]

        if membership.role not in allowed_roles:
            raise PermissionDenied(
                "You do not have permission to create attendance records."
            )

        employee = serializer.validated_data["employee"]

        if employee.organization_id != membership.organization_id:
            raise PermissionDenied(
                "This employee does not belong to your organization."
            )

        if membership.role == Membership.Role.MANAGER:
            if not membership.branches.filter(
                id=employee.branch_id
            ).exists():
                raise PermissionDenied(
                    "You can only create attendance for employees in your assigned branches."
                )

        serializer.save(organization=membership.organization)



class ClockInView(AttendanceBaseView, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        membership = self.get_membership()

        employee = Employee.objects.filter(
            user=request.user,
            organization=membership.organization,
        ).first()

        if not employee:
            raise PermissionDenied(
                "No employee profile is linked to this account."
            )

        today = timezone.localdate()

        attendance, created = Attendance.objects.get_or_create(
            organization=membership.organization,
            employee=employee,
            date=today,
            defaults={
                "clock_in": timezone.now(),
                "status": Attendance.Status.PRESENT,
            },
        )

        if not created:
            if attendance.clock_in:
                raise ValidationError(
                    "You have already clocked in today."
                )

            attendance.clock_in = timezone.now()
            attendance.save(
                update_fields=["clock_in", "updated_at"]
            )

        return Response(
            AttendanceSerializer(attendance).data
        )


class ClockOutView(AttendanceBaseView, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        membership = self.get_membership()

        employee = Employee.objects.filter(
            user=request.user,
            organization=membership.organization,
        ).first()

        if not employee:
            raise PermissionDenied(
                "No employee profile is linked to this account."
            )

        attendance = Attendance.objects.filter(
            organization=membership.organization,
            employee=employee,
            date=timezone.localdate(),
        ).first()

        if not attendance or not attendance.clock_in:
            raise ValidationError(
                "You have not clocked in today."
            )

        if attendance.clock_out:
            raise ValidationError(
                "You have already clocked out today."
            )

        attendance.clock_out = timezone.now()

        attendance.save(
            update_fields=["clock_out", "updated_at"]
        )

        return Response(
            AttendanceSerializer(attendance).data
        )



class MyAttendanceHistoryView(AttendanceBaseView, generics.ListAPIView):
    serializer_class = AttendanceSerializer
    permission_classes = [IsAuthenticated]

    ordering_fields = [
        "date",
        "clock_in",
        "clock_out",
        "status",
    ]
    ordering = ["-date"]

    def get_queryset(self):
        membership = self.get_membership()

        queryset = Attendance.objects.filter(
            organization=membership.organization
        ).select_related(
            "employee"
        ).order_by("-date")

        # Managers can only see attendance in assigned branches.
        if membership.role == Membership.Role.MANAGER:
            queryset = queryset.filter(
                employee__branch__in=membership.branches.all()
            )

        # Employees can only see their own attendance.
        elif membership.role == Membership.Role.EMPLOYEE:
            employee = Employee.objects.filter(
                user=self.request.user,
                organization=membership.organization,
            ).first()

            if not employee:
                raise PermissionDenied(
                    "No employee profile is linked to this account."
                )

            queryset = queryset.filter(employee=employee)

        return queryset


class MyAttendanceSummaryView(AttendanceBaseView, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        membership = self.get_membership()

        employee = Employee.objects.filter(
            user=request.user,
            organization=membership.organization,
        ).first()

        if not employee:
            raise PermissionDenied(
                "No employee profile is linked to this account."
            )

        try:
            year = int(
                request.query_params.get(
                    "year", timezone.localdate().year
                )
            )
            month = int(
                request.query_params.get(
                    "month", timezone.localdate().month
                )
            )

            date(year, month, 1)

        except (ValueError, TypeError):
            raise ValidationError(
                {"detail": "Provide a valid year and month."}
            )

        records = Attendance.objects.filter(
            organization=membership.organization,
            employee=employee,
            date__year=year,
            date__month=month,
        )

        summary = records.aggregate(
            total_days=Count("id"),
            present_days=Count(
                "id", filter=Q(status=Attendance.Status.PRESENT)
            ),
            late_days=Count(
                "id", filter=Q(status=Attendance.Status.LATE)
            ),
            half_days=Count(
                "id", filter=Q(status=Attendance.Status.HALF_DAY)
            ),
            absent_days=Count(
                "id", filter=Q(status=Attendance.Status.ABSENT)
            ),
            leave_days=Count(
                "id", filter=Q(status=Attendance.Status.ON_LEAVE)
            ),
        )

        return Response({
            "employee": f"{employee.first_name} {employee.last_name}",
            "year": year,
            "month": month,
            "summary": summary,
        })
