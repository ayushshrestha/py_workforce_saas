
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.db import transaction

from rest_framework import generics, serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.employees.models import Employee
from apps.organizations.models import Membership

from .models import DailyReport, DailyReportReview

from .serializers import (
    DailyReportSerializer,
    DailyReportReviewSerializer,
)


class DailyReportBaseView:

    def get_membership(self):
        organization_id = self.request.query_params.get(
            "organization_id"
        )

        if not organization_id:
            raise ValidationError({
                "organization_id": "This parameter is required."
            })

        try:
            organization_id = serializers.UUIDField().run_validation(
                organization_id
            )
        except ValidationError:
            raise ValidationError({
                "organization_id": "Provide a valid organization UUID."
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

    def get_report_queryset(self):

        membership = self.get_membership()

        queryset = DailyReport.objects.filter(
            organization=membership.organization
        ).select_related(
            "organization",
            "employee",
            "reviewed_by",
        ).prefetch_related(
            "task_entries__task_assignment__task",
            "reviews__reviewer",
        )

        # Employees can only view their own reports.
        if membership.role == Membership.Role.EMPLOYEE:

            queryset = queryset.filter(
                employee__user=self.request.user
            )

        # Managers can only view reports from assigned branches.
        elif membership.role == Membership.Role.MANAGER:

            queryset = queryset.filter(
                employee__branch__in=membership.branches.all()
            )

        return queryset


class DailyReportListCreateView(
    DailyReportBaseView,
    generics.ListCreateAPIView,
):

    serializer_class = DailyReportSerializer
    permission_classes = [IsAuthenticated]

    ordering_fields = [
        "report_date",
        "status",
        "created_at",
        "updated_at",
    ]
    ordering = ["-report_date", "-created_at"]

    def get_queryset(self):
        return self.get_report_queryset()

    def perform_create(self, serializer):

        membership = self.get_membership()

        if membership.role != Membership.Role.EMPLOYEE:
            raise PermissionDenied(
                "Only employees can create daily reports."
            )

        serializer.save()


class DailyReportDetailView(
    DailyReportBaseView,
    generics.RetrieveUpdateAPIView,
):

    serializer_class = DailyReportSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return self.get_report_queryset()

    def perform_update(self, serializer):

        membership = self.get_membership()

        if membership.role != Membership.Role.EMPLOYEE:
            raise PermissionDenied(
                "Only employees can update their daily reports."
            )

        if serializer.instance.employee.user_id != self.request.user.id:
            raise PermissionDenied(
                "You cannot update another employee's report."
            )

        serializer.save()


class DailyReportSubmitView(
    DailyReportBaseView,
    APIView,
):

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):

        membership = self.get_membership()

        if membership.role != Membership.Role.EMPLOYEE:
            raise PermissionDenied(
                "Only employees can submit daily reports."
            )

        report = self.get_report_queryset().filter(
            pk=pk
        ).first()

        if not report:
            raise ValidationError(
                "Daily report not found."
            )

        if report.status not in [
            DailyReport.Status.DRAFT,
            DailyReport.Status.NEEDS_REVISION,
        ]:
            raise ValidationError(
                "Only draft or revision-requested reports can be submitted."
            )

        report.status = DailyReport.Status.SUBMITTED
        report.submitted_at = timezone.now()

        report.save(
            update_fields=[
                "status",
                "submitted_at",
                "updated_at",
            ]
        )

        return Response(
            DailyReportSerializer(
                report,
                context={"request": request},
            ).data
        )


class DailyReportReviewView(
    DailyReportBaseView,
    APIView,
):

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):

        membership = self.get_membership()

        allowed_roles = [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
            Membership.Role.MANAGER,
        ]

        if membership.role not in allowed_roles:
            raise PermissionDenied(
                "You do not have permission to review daily reports."
            )

        report = get_object_or_404(
            self.get_report_queryset(),
            pk=pk,
        )

        if report.status != DailyReport.Status.SUBMITTED:
            raise ValidationError(
                "Only submitted reports can be reviewed."
            )

        serializer = DailyReportReviewSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        decision = serializer.validated_data["decision"]
        feedback = serializer.validated_data.get(
            "manager_feedback", ""
        )

        # Save review history and update the current report
        # together so neither operation succeeds alone.
        with transaction.atomic():

            DailyReportReview.objects.create(
                report=report,
                reviewer=request.user,
                decision=decision,
                feedback=feedback,
            )

            report.status = decision
            report.manager_feedback = feedback
            report.reviewed_by = request.user
            report.reviewed_at = timezone.now()

            report.save(
                update_fields=[
                    "status",
                    "manager_feedback",
                    "reviewed_by",
                    "reviewed_at",
                    "updated_at",
                ]
            )

        return Response(
            DailyReportSerializer(
                report,
                context={"request": request},
            ).data
        )

