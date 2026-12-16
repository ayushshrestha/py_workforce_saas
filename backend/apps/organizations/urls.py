from django.urls import path

from .views import OrganizationRegistrationView
from .profile_views import MyOrganizationView
from .branch_views import BranchDetailView, BranchListCreateView

urlpatterns = [
    path(
        "register/",
        OrganizationRegistrationView.as_view(),
        name="organization-register",
    ),
    path(
        "me/",
        MyOrganizationView.as_view(),
        name="my-organization",
    ),
    path(
        "branches/",
        BranchListCreateView.as_view(),
        name="branch-list-create",
    ),
    path(
    "branches/<uuid:pk>/",
    BranchDetailView.as_view(),
    name="branch-detail",
),
]
