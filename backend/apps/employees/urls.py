from django.urls import path

from .views import (
    EmployeeListCreateView,
    EmployeeAccountCreateView,
    MyProfileView,
    EmployeeDetailView,
    DepartmentListCreateView,
    DepartmentDetailView,
    DesignationListCreateView,
    DesignationDetailView,
)

urlpatterns = [
    # Employee APIs
    path("", EmployeeListCreateView.as_view(), name="employee-list-create"),
    path("me/", MyProfileView.as_view(), name="employee-my-profile"),
    path(
        "<uuid:employee_id>/create-account/",
        EmployeeAccountCreateView.as_view(),
        name="employee-create-account",
    ),
    path(
        "<uuid:pk>/",
        EmployeeDetailView.as_view(),
        name="employee-detail",
    ),

    # Department APIs

    path(
        "departments/",
        DepartmentListCreateView.as_view(),
        name="department-list-create",
    ),

    path(
        "departments/<uuid:pk>/",
        DepartmentDetailView.as_view(),
        name="department-detail",
    ),

    # Designation APIs
    path(
        "designations/",
        DesignationListCreateView.as_view(),
        name="designation-list-create",
    ),

    path(
        "designations/<uuid:pk>/",
        DesignationDetailView.as_view(),
        name="designation-detail",
    ),
]
