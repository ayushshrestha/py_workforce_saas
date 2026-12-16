
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from .models import Membership
from .permissions import IsOrganizationMember


class MyOrganizationView(APIView):
    permission_classes = [
        IsAuthenticated,
        IsOrganizationMember,
    ]

    def get(self, request):
        memberships = (
            Membership.objects
            .filter(
                user=request.user,
                is_active=True,
            )
            .select_related("organization")
            .prefetch_related("branches")
        )

        organizations = []

        for membership in memberships:
            organization = membership.organization

            if membership.role in [
                Membership.Role.OWNER,
                Membership.Role.ADMIN,
            ]:
                branches = organization.branches.all()
            else:
                branches = membership.branches.all()

            organizations.append({
                "id": str(organization.id),
                "name": organization.name,
                "slug": organization.slug,
                "timezone": organization.timezone,
                "currency": organization.currency,
                "role": membership.role,
                "branches": [
                    {
                        "id": str(branch.id),
                        "name": branch.name,
                        "code": branch.code,
                    }
                    for branch in branches
                ],
            })

        return Response({
            "user": {
                "id": str(request.user.id),
                "email": request.user.email,
                "name": request.user.first_name,
            },
            "organizations": organizations,
        })
