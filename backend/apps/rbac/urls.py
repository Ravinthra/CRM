"""RBAC URL routes."""

from django.urls import path

from apps.rbac.views import PermissionCatalogView, RoleListCreateView, RolePermissionsUpdateView

urlpatterns = [
    path("rbac/permissions/", PermissionCatalogView.as_view(), name="rbac-permissions"),
    path("rbac/roles/", RoleListCreateView.as_view(), name="rbac-roles"),
    path(
        "rbac/roles/<uuid:role_id>/permissions/",
        RolePermissionsUpdateView.as_view(),
        name="rbac-role-permissions-update",
    ),
]
