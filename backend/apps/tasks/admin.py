
from django.contrib import admin

from .models import Task, TaskAssignment


class TaskAssignmentInline(admin.TabularInline):
    model = TaskAssignment
    extra = 0
    fields = (
        "employee",
        "status",
        "progress",
        "assigned_at",
        "completed_at",
    )
    readonly_fields = ("assigned_at", "completed_at")


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):

    list_display = (
        "title",
        "organization",
        "assignment_type",
        "branch",
        "priority",
        "due_date",
        "created_by",
    )

    list_filter = (
        "assignment_type",
        "priority",
        "organization",
        "branch",
    )

    search_fields = (
        "title",
        "description",
        "organization__name",
        "created_by__email",
    )

    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
    )

    list_select_related = (
        "organization",
        "branch",
        "created_by",
    )

    inlines = [TaskAssignmentInline]


@admin.register(TaskAssignment)
class TaskAssignmentAdmin(admin.ModelAdmin):

    list_display = (
        "task",
        "employee",
        "status",
        "progress",
        "assigned_at",
        "completed_at",
    )

    list_filter = (
        "status",
        "task__priority",
        "task__organization",
    )

    search_fields = (
        "task__title",
        "employee__first_name",
        "employee__last_name",
        "employee__employee_id",
    )

    readonly_fields = (
        "id",
        "assigned_at",
        "updated_at",
    )
