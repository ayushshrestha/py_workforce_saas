
from rest_framework import serializers

from django.contrib.auth import get_user_model
from django.db import transaction

from apps.organizations.models import Membership
from .models import Department, Designation, Employee

User = get_user_model()



class DepartmentSerializer(serializers.ModelSerializer):

    class Meta:
        model = Department
        fields = [
            "id",
            "name",
            "description",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_name(self, value):
        request = self.context.get("request")
        organization_id = request.query_params.get("organization_id")

        duplicate = Department.objects.filter(
            organization_id=organization_id,
            name__iexact=value.strip(),
        )

        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)

        if duplicate.exists():
            raise serializers.ValidationError(
                "This department already exists in this organization."
            )

        return value.strip()



class DesignationSerializer(serializers.ModelSerializer):

    class Meta:
        model = Designation
        fields = [
            "id",
            "name",
            "description",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_name(self, value):
        request = self.context.get("request")
        organization_id = request.query_params.get("organization_id")

        duplicate = Designation.objects.filter(
            organization_id=organization_id,
            name__iexact=value.strip(),
        )

        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)

        if duplicate.exists():
            raise serializers.ValidationError(
                "This designation already exists in this organization."
            )

        return value.strip()



class EmployeeSerializer(serializers.ModelSerializer):

    class Meta:
        model = Employee
        fields = [
            "id",
            "employee_id",
            "first_name",
            "last_name",
            "email",
            "phone",
            "date_of_birth",
            "address",
            "branch",
            "department",
            "designation",
            "manager",
            "employment_type",
            "joining_date",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        request = self.context["request"]
        organization_id = request.query_params.get("organization_id")

        membership = Membership.objects.filter(
            organization_id=organization_id,
            user=request.user,
            is_active=True,
        ).select_related("organization").first()

        if not membership:
            raise serializers.ValidationError(
                "You do not have access to this organization."
            )

        organization = membership.organization

        employee_id = attrs.get("employee_id")


        if employee_id:
            duplicate_qs = Employee.objects.filter(
                organization=organization,
                employee_id=employee_id,
            )

            # Exclude the current employee when updating.
            if self.instance:
                duplicate_qs = duplicate_qs.exclude(
                    pk=self.instance.pk
                )

            if duplicate_qs.exists():
                raise serializers.ValidationError({
                    "employee_id": "This employee ID already exists in this organization."
                })


        related_fields = [
            "branch",
            "department",
            "designation",
            "manager",
        ]

        for field in related_fields:
            related_object = attrs.get(field)

            if (
                related_object
                and related_object.organization_id != organization.id
            ):
                raise serializers.ValidationError({
                    field: "This record does not belong to your organization."
                })

        return attrs


class EmployeeAccountSerializer(serializers.Serializer):

    password = serializers.CharField(
        write_only=True,
        min_length=8,
    )

    @transaction.atomic
    def create(self, validated_data):
        employee = self.context["employee"]

        if employee.user_id:
            raise serializers.ValidationError(
                "This employee already has a login account."
            )

        if not employee.email:
            raise serializers.ValidationError(
                "Employee email is required."
            )

        if User.objects.filter(email__iexact=employee.email).exists():
            raise serializers.ValidationError(
                "A user account with this email already exists."
            )

        user = User.objects.create_user(
            email=employee.email,
            password=validated_data["password"],
            first_name=employee.first_name,
            last_name=employee.last_name,
        )

        employee.user = user
        employee.save(update_fields=["user"])

        membership = Membership.objects.create(
            organization=employee.organization,
            user=user,
            role=Membership.Role.EMPLOYEE,
        )

        if employee.branch_id:
            membership.branches.add(employee.branch)

        return employee
