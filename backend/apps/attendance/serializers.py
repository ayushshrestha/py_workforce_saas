
from rest_framework import serializers

from apps.organizations.models import Membership
from apps.employees.models import Employee
from .models import Attendance


class AttendanceSerializer(serializers.ModelSerializer):

    employee_name = serializers.SerializerMethodField()

    class Meta:
        model = Attendance
        fields = [
            "id",
            "employee",
            "employee_name",
            "date",
            "clock_in",
            "clock_out",
            "status",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "clock_in",
            "clock_out",
            "created_at",
            "updated_at",
        ]

    def get_employee_name(self, obj):
        return f"{obj.employee.first_name} {obj.employee.last_name}"

    def validate_employee(self, employee):
        request = self.context["request"]
        organization_id = request.query_params.get("organization_id")

        membership = Membership.objects.filter(
            organization_id=organization_id,
            user=request.user,
            is_active=True,
        ).first()

        if not membership:
            raise serializers.ValidationError(
                "You do not have access to this organization."
            )

        if employee.organization_id != membership.organization_id:
            raise serializers.ValidationError(
                "This employee does not belong to your organization."
            )

        return employee
