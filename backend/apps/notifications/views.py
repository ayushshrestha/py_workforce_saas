from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.shortcuts import get_object_or_404

from apps.organizations.models import Membership

from .models import Notification
from .serializers import NotificationSerializer


class NotificationBaseView(APIView):
    permission_classes = [IsAuthenticated]

    def get_membership(self):
        if hasattr(self, "_membership"):
            return self._membership

        organization_id = self.request.query_params.get("organization_id")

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

        self._membership = membership
        return self._membership

    def get_notification_queryset(self):
        membership = self.get_membership()

        return Notification.objects.filter(
            organization=membership.organization,
            recipient=self.request.user,
        ).select_related(
            "organization",
            "recipient",
        )


class NotificationListView(NotificationBaseView):
    ordering_fields = [
        "created_at",
        "read_at",
        "is_read",
        "type",
    ]

    def get(self, request, *args, **kwargs):
        queryset = self.get_notification_queryset()

        unread = request.query_params.get("unread")

        if unread is not None:
            if unread.lower() not in ["true", "false"]:
                raise ValidationError({
                    "unread": "Use true or false."
                })

            queryset = queryset.filter(
                is_read=(unread.lower() == "false")
            )

        ordering = request.query_params.get(
            "ordering",
            "-created_at",
        )

        allowed_fields = self.ordering_fields

        ordering_fields = [
            field.lstrip("-") for field in ordering.split(",")
        ]

        if not all(field in allowed_fields for field in ordering_fields):
            raise ValidationError({
                "ordering": "Invalid ordering field."
            })

        queryset = queryset.order_by(*ordering.split(","))

        counts = self.get_notification_queryset().aggregate(
            unread=Count("id", filter=Q(is_read=False)),
        )

        unread_count = counts["unread"]

        serializer = NotificationSerializer(
            queryset,
            many=True,
        )

        return Response({
            "count": queryset.count(),
            "unread_count": unread_count,
            "results": serializer.data,
        })


class NotificationMarkReadView(NotificationBaseView):
    def post(self, request, pk, *args, **kwargs):
        notification = get_object_or_404(
            self.get_notification_queryset(),
            pk=pk,
        )

        if not notification.is_read:
            notification.is_read = True
            notification.read_at = timezone.now()
            notification.save(
                update_fields=["is_read", "read_at"]
            )

        return Response(
            NotificationSerializer(notification).data,
            status=status.HTTP_200_OK,
        )


class NotificationMarkAllReadView(NotificationBaseView):
    def post(self, request, *args, **kwargs):
        queryset = self.get_notification_queryset().filter(
            is_read=False
        )

        now = timezone.now()

        updated_count = queryset.update(
            is_read=True,
            read_at=now,
        )

        return Response({
            "message": "All notifications marked as read.",
            "updated_count": updated_count,
        })
