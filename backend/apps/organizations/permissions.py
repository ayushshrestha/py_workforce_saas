
from rest_framework.permissions import BasePermission

from .models import Membership


class IsOrganizationMember(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and Membership.objects.filter(
                user=request.user,
                is_active=True,
            ).exists()
        )
