
from django.urls import path

from .views import (
    AttendanceListCreateView,
    ClockInView,
    ClockOutView,
    MyAttendanceHistoryView,
    MyAttendanceSummaryView,
)

urlpatterns = [
    path("", AttendanceListCreateView.as_view(), name="attendance-list"),
    path("clock-in/", ClockInView.as_view(), name="clock-in"),
    path("clock-out/", ClockOutView.as_view(), name="clock-out"),
    path("my-history/", MyAttendanceHistoryView.as_view(), name="my-attendance-history"),
    path("my-summary/", MyAttendanceSummaryView.as_view(), name="my-attendance-summary"),
]
