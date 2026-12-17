
from django.contrib import admin

from .models import DailyReport, DailyReportTask


class DailyReportTaskInline(admin.TabularInline):
    model = DailyReportTask
    extra = 0

    readonly_fields = (
        "created_at",
        "updated_at",
    )


@admin.register(DailyReport)
class DailyReportAdmin(admin.ModelAdmin):

    list_display = (
        "employee",
        "organization",
        "report_date",
        "hours_worked",
        "status",
        "reviewed_by",
    )

    list_filter = (
        "status",
        "report_date",
        "organization",
    )

    search_fields = (
        "employee__first_name",
        "employee__last_name",
        "employee__employee_id",
        "summary",
    )

    readonly_fields = (
        "id",
        "submitted_at",
        "reviewed_at",
        "created_at",
        "updated_at",
    )

    inlines = [DailyReportTaskInline]


@admin.register(DailyReportTask)
class DailyReportTaskAdmin(admin.ModelAdmin):

    list_display = (
        "report",
        "task_assignment",
        "hours_spent",
        "created_at",
    )

    list_filter = (
        "report__status",
        "report__organization",
    )

    search_fields = (
        "report__employee__first_name",
        "task_assignment__task__title",
    )

    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
    )
