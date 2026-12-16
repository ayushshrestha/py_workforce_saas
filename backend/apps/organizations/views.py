
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.throttling import ScopedRateThrottle

from .serializers import OrganizationRegistrationSerializer


class OrganizationRegistrationView(generics.GenericAPIView):
    serializer_class = OrganizationRegistrationSerializer
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "registration"

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        result = serializer.save()

        user = result["user"]
        organization = result["organization"]

        refresh = RefreshToken.for_user(user)

        return Response(
            {
                "message": "Organization registered successfully.",
                "user": {
                    "id": str(user.id),
                    "email": user.email,
                    "name": user.first_name,
                },
                "organization": {
                    "id": str(organization.id),
                    "name": organization.name,
                    "slug": organization.slug,
                },
                "tokens": {
                    "refresh": str(refresh),
                    "access": str(refresh.access_token),
                },
            },
            status=status.HTTP_201_CREATED,
        )
