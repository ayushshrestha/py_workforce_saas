
from django.urls import path

from .views import (
    TaskListCreateView,
    TaskDetailView,
    TaskAssignmentProgressView,
)


urlpatterns = [
    path(
        "",
        TaskListCreateView.as_view(),
        name="task-list-create",
    ),
    path(
        "<uuid:pk>/",
        TaskDetailView.as_view(),
        name="task-detail",
    ),
    path(
        "assignments/<uuid:pk>/progress/",
        TaskAssignmentProgressView.as_view(),
        name="task-assignment-progress",
    ),
]
