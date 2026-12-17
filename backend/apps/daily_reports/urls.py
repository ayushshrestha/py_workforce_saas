
from django.urls import path

from .views import (
    DailyReportListCreateView,
    DailyReportDetailView,
    DailyReportSubmitView,
    DailyReportReviewView,
)


urlpatterns = [
    path(
        "",
        DailyReportListCreateView.as_view(),
        name="daily-report-list-create",
    ),
    path(
        "<uuid:pk>/",
        DailyReportDetailView.as_view(),
        name="daily-report-detail",
    ),
    path(
        "<uuid:pk>/submit/",
        DailyReportSubmitView.as_view(),
        name="daily-report-submit",
    ),
    path(
        "<uuid:pk>/review/",
        DailyReportReviewView.as_view(),
        name="daily-report-review",
    ),
]
