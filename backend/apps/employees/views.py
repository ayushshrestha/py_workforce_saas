from rest_framework import serializers
from rest_framework import generics
from rest_framework.exceptions import (
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.permissions import IsAuthenticated

from apps.organizations.models import Membership, Branch

from .models import Employee, Department, Designation

from .serializers import (
    EmployeeSerializer,
    EmployeeAccountSerializer,
    DepartmentSerializer,
    DesignationSerializer,
)

from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import NotFound
from rest_framework import status


class EmployeeListCreateView(generics.ListCreateAPIView):
    serializer_class = EmployeeSerializer
    permission_classes = [IsAuthenticated]

    ordering_fields = [
        "employee_id",
        "first_name",
        "last_name",
        "joining_date",
        "created_at",
    ]
    ordering = ["employee_id"]

    def get_membership(self):
        if hasattr(self, "_membership"):
            return self._membership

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

        self._membership = membership
        return self._membership
    
    def get_queryset(self):
        membership = self.get_membership()

        queryset = Employee.objects.filter(
            organization=membership.organization
        ).select_related(
            "branch",
            "department",
            "designation",
            "manager",
            "user",
        )

        # Role-based restrictions.
        if membership.role == Membership.Role.MANAGER:
            queryset = queryset.filter(
                branch__in=membership.branches.all()
            )

        elif membership.role == Membership.Role.EMPLOYEE:
            queryset = queryset.filter(user=self.request.user)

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
                    "You cannot filter employees by branch."
                )

            if membership.role == Membership.Role.MANAGER:
                if not membership.branches.filter(id=branch.id).exists():
                    raise PermissionDenied(
                        "You cannot access employees in this branch."
                    )

            queryset = queryset.filter(branch=branch)

        # Department filter.
        department_id = self.request.query_params.get("department")

        if department_id:
            department_id = serializers.UUIDField().run_validation(
                department_id
            )

            department = Department.objects.filter(
                id=department_id,
                organization=membership.organization,
            ).first()

            if not department:
                raise ValidationError({
                    "department": "Invalid department for this organization."
                })

            queryset = queryset.filter(department=department)

        # Status filter.
        employee_status = self.request.query_params.get("status")

        if employee_status:
            if employee_status not in Employee.Status.values:
                raise ValidationError({
                    "status": "Invalid employee status."
                })

            queryset = queryset.filter(status=employee_status)

        # Employment type filter.
        employment_type = self.request.query_params.get("employment_type")

        if employment_type:
            if employment_type not in Employee.EmploymentType.values:
                raise ValidationError({
                    "employment_type": "Invalid employment type."
                })

            queryset = queryset.filter(
                employment_type=employment_type
            )

        return queryset

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["membership"] = self.get_membership()
        return context

    def perform_create(self, serializer):
        membership = self.get_membership()

        allowed_roles = [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
            Membership.Role.MANAGER,
        ]

        if membership.role not in allowed_roles:
            raise PermissionDenied(
                "You do not have permission to create employees."
            )

        # Managers can only create employees in their assigned branches.
        if membership.role == Membership.Role.MANAGER:
            branch = serializer.validated_data.get("branch")

            if not branch or not membership.branches.filter(
                id=branch.id
            ).exists():
                raise PermissionDenied(
                    "You can only create employees in your assigned branches."
                )

        serializer.save(organization=membership.organization)


class MyProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        organization_id = request.query_params.get("organization_id")

        if not organization_id:
            raise ValidationError({
                "organization_id": "This parameter is required."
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

        employee = Employee.objects.filter(
            user=self.request.user,
            organization=membership.organization,
        ).select_related(
            "organization",
            "branch",
            "department",
            "designation",
            "manager",
        ).first()

        if not employee:
            raise NotFound(
                "No employee profile is linked to this account."
            )

        serializer = EmployeeSerializer(employee)
        return Response(serializer.data)




class EmployeeAccountCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, employee_id):
        organization_id = request.query_params.get("organization_id")

        if not organization_id:
            raise ValidationError({
                "organization_id": "This parameter is required."
            })

        membership = Membership.objects.filter(
            organization_id=organization_id,
            user=request.user,
            is_active=True,
        ).first()

        if not membership:
            raise PermissionDenied(
                "You do not have access to this organization."
            )

        allowed_roles = [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]

        if membership.role not in allowed_roles:
            raise PermissionDenied(
                "Only owners and admins can create employee accounts."
            )

        employee = get_object_or_404(
            Employee,
            id=employee_id,
            organization=membership.organization,
        )

        serializer = EmployeeAccountSerializer(
            data=request.data,
            context={"employee": employee},
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(
            {
                "message": "Employee login account created successfully.",
                "employee_id": str(employee.id),
                "email": employee.user.email,
            },
            status=status.HTTP_201_CREATED,
        )



class EmployeeDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = EmployeeSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch", "head", "options"]

    def get_membership(self):
        if hasattr(self, "_membership"):
            return self._membership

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

        self._membership = membership
        return self._membership

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["membership"] = self.get_membership()
        return context
        
    def get_queryset(self):
        membership = self.get_membership()

        queryset = Employee.objects.filter(
            organization=membership.organization
        ).select_related(
            "branch",
            "department",
            "designation",
            "manager",
            "user",
        )

        if membership.role == Membership.Role.MANAGER:
            queryset = queryset.filter(
                branch__in=membership.branches.all()
            )

        elif membership.role == Membership.Role.EMPLOYEE:
            queryset = queryset.filter(user=self.request.user)

        return queryset

    def perform_update(self, serializer):
        membership = self.get_membership()

        allowed_roles = [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
            Membership.Role.MANAGER,
        ]

        if membership.role not in allowed_roles:
            raise PermissionDenied(
                "You do not have permission to update employees."
            )

        # Managers can only assign employees to their branches.
        if membership.role == Membership.Role.MANAGER:
            new_branch = serializer.validated_data.get(
                "branch",
                serializer.instance.branch,
            )

            if not new_branch or not membership.branches.filter(
                id=new_branch.id
            ).exists():
                raise PermissionDenied(
                    "You can only assign employees to your assigned branches."
                )

        employee = serializer.save()

        # Synchronize the employee's branch access.
        if employee.user_id:
            employee_membership = Membership.objects.filter(
                organization=employee.organization,
                user=employee.user,
                is_active=True,
            ).first()

            if employee_membership:
                if employee.branch_id:
                    employee_membership.branches.set([employee.branch])
                else:
                    employee_membership.branches.clear()


class OrganizationBaseView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]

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



class DepartmentListCreateView(OrganizationBaseView):

    def get(self, request):
        membership = self.get_membership()

        departments = Department.objects.filter(
            organization=membership.organization
        )

        serializer = DepartmentSerializer(
            departments,
            many=True,
        )

        return Response(serializer.data)

    def post(self, request):
        membership = self.get_membership()

        if membership.role not in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            raise PermissionDenied(
                "Only owners and admins can create departments."
            )

        serializer = DepartmentSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)

        department = serializer.save(
            organization=membership.organization
        )

        return Response(
            DepartmentSerializer(department).data,
            status=status.HTTP_201_CREATED,
        )


class DepartmentDetailView(OrganizationBaseView):

    def get_object(self):
        membership = self.get_membership()

        return get_object_or_404(
            Department,
            id=self.kwargs["pk"],
            organization=membership.organization,
        )

    def get(self, request, pk):
        department = self.get_object()
        serializer = DepartmentSerializer(department)
        return Response(serializer.data)

    def put(self, request, pk):
        return self.update_department(request, pk, partial=False)

    def patch(self, request, pk):
        return self.update_department(request, pk, partial=True)

    def update_department(self, request, pk, partial):
        membership = self.get_membership()

        if membership.role not in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            raise PermissionDenied(
                "Only owners and admins can update departments."
            )

        department = self.get_object()

        serializer = DepartmentSerializer(
            department,
            data=request.data,
            partial=partial,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data)

    def delete(self, request, pk):
        membership = self.get_membership()

        if membership.role not in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            raise PermissionDenied(
                "Only owners and admins can delete departments."
            )

        department = self.get_object()
        department.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)

class DesignationListCreateView(OrganizationBaseView):

    def get(self, request):
        membership = self.get_membership()

        designations = Designation.objects.filter(
            organization=membership.organization
        )

        serializer = DesignationSerializer(
            designations,
            many=True,
        )

        return Response(serializer.data)

    def post(self, request):
        membership = self.get_membership()

        if membership.role not in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            raise PermissionDenied(
                "Only owners and admins can create designations."
            )

        serializer = DesignationSerializer(
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        designation = serializer.save(
            organization=membership.organization
        )

        return Response(
            DesignationSerializer(designation).data,
            status=status.HTTP_201_CREATED,
        )

class DesignationDetailView(OrganizationBaseView):

    def get_object(self):
        membership = self.get_membership()

        return get_object_or_404(
            Designation,
            id=self.kwargs["pk"],
            organization=membership.organization,
        )

    def get(self, request, pk):
        designation = self.get_object()
        serializer = DesignationSerializer(designation)
        return Response(serializer.data)

    def put(self, request, pk):
        return self.update_designation(request, pk, partial=False)

    def patch(self, request, pk):
        return self.update_designation(request, pk, partial=True)

    def update_designation(self, request, pk, partial):
        membership = self.get_membership()

        if membership.role not in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            raise PermissionDenied(
                "Only owners and admins can update designations."
            )

        designation = self.get_object()

        serializer = DesignationSerializer(
            designation,
            data=request.data,
            partial=partial,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data)

    def delete(self, request, pk):
        membership = self.get_membership()

        if membership.role not in [
            Membership.Role.OWNER,
            Membership.Role.ADMIN,
        ]:
            raise PermissionDenied(
                "Only owners and admins can delete designations."
            )

        designation = self.get_object()
        designation.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)
