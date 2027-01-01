from uuid import UUID

from rest_framework import generics
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated

from .models import Branch, Membership
from .serializers import BranchSerializer

class BranchListCreateView(generics.ListCreateAPIView):
    serializer_class = BranchSerializer
    permission_classes = [IsAuthenticated]

    def get_membership(self):
        organization_id = self.request.query_params.get("organization_id")

        if not organization_id:
            raise ValidationError({
                "organization_id": "This parameter is required."
            })

        try:
            organization_id = UUID(organization_id)
        except (ValueError, TypeError, AttributeError):
            raise ValidationError({
                "organization_id": "A valid UUID is required."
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

    def get_queryset(self):
        membership = self.get_membership()

        queryset = Branch.objects.filter(
            organization=membership.organization
        )

        # Owners and admins can see every branch.
        if membership.role in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            return queryset

        # Managers and employees see only assigned branches.
        return queryset.filter(
            memberships__user=self.request.user,
            memberships__is_active=True,
        ).distinct()

    def perform_create(self, serializer):
        membership = self.get_membership()

        allowed_roles = [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]

        if membership.role not in allowed_roles:
            raise PermissionDenied(
                "Only owners and admins can create branches."
            )

        serializer.save(organization=membership.organization)


    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["organization"] = self.get_membership().organization
        return context



class BranchDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = BranchSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "pk"

    def get_membership(self):
        organization_id = self.request.query_params.get("organization_id")

        if not organization_id:
            raise ValidationError({
                "organization_id": "This parameter is required."
            })

        try:
            organization_id = UUID(organization_id)
        except (ValueError, TypeError, AttributeError):
            raise ValidationError({
                "organization_id": "A valid UUID is required."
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

    def get_queryset(self):
        membership = self.get_membership()

        queryset = Branch.objects.filter(
            organization=membership.organization
        )

        if membership.role in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            return queryset

        return queryset.filter(
            memberships__user=self.request.user,
            memberships__is_active=True,
        ).distinct()

    def check_edit_permission(self):
        membership = self.get_membership()

        if membership.role not in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            raise PermissionDenied(
                "Only owners and admins can update or delete branches."
            )

    def perform_update(self, serializer):
        self.check_edit_permission()
        serializer.save()

    def perform_destroy(self, instance):
        self.check_edit_permission()
        instance.delete()
