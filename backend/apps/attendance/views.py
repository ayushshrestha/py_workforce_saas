from django.db.models import Count
from datetime import date
from datetime import date
from django.db.models import Count, Q
from django.db import models
from django.utils import timezone
from django.utils.dateparse import parse_date

from rest_framework import generics
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.employees.models import Employee
from apps.organizations.models import Membership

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
        ).select_related("employee").order_by("-date")

        # Employees can only view their own attendance.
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

        # Managers can only view attendance for assigned branches.
        elif membership.role == Membership.Role.MANAGER:
            queryset = queryset.filter(
                employee__branch__in=membership.branches.all()
            )


        return queryset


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
