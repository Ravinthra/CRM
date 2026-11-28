"""DRF portal-boundary and dynamic RBAC permission classes (zero hardcoded role shortcuts)."""

from __future__ import annotations

from rest_framework.permissions import BasePermission

from apps.accounts.models import PortalType
from apps.rbac.services import user_has_permission


def _token_portal_scope(request) -> str | None:
    auth = getattr(request, "auth", None)
    if isinstance(auth, dict) or hasattr(auth, "get"):
        scope = auth.get("portal_scope")
        if scope:
            return str(scope)
    return getattr(request.user, "portal_type", None)


class IsStaffPortalUser(BasePermission):
    """Allow strictly authenticated Staff portal users bound to a tenant company."""

    message = "Staff portal access is required."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if user.portal_type != PortalType.STAFF or user.company_id is None:
            return False
        return _token_portal_scope(request) == PortalType.STAFF


class IsClientPortalUser(BasePermission):
    """Allow strictly authenticated Client portal users bound to a tenant company."""

    message = "Client portal access is required."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if user.portal_type != PortalType.CLIENT or user.company_id is None:
            return False
        return _token_portal_scope(request) == PortalType.CLIENT


class IsCandidatePortalUser(BasePermission):
    """Allow strictly authenticated Candidate portal users bound to a tenant company."""

    message = "Candidate portal access is required."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if user.portal_type != PortalType.CANDIDATE or user.company_id is None:
            return False
        return _token_portal_scope(request) == PortalType.CANDIDATE


class IsSuperAdminUser(BasePermission):
    """Allow strictly platform Super Admin support accounts (distinct from tenant Admins)."""

    message = "Platform Super Admin privileges are required."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or not user.is_active:
            return False
        return (
            user.portal_type == PortalType.SUPER_ADMIN
            and user.company_id is None
            and _token_portal_scope(request) == PortalType.SUPER_ADMIN
        )


class HasDynamicRBACPermission(BasePermission):
    """Enforce live DB role_permissions check per view `required_permission` or `permission_map`."""

    message = "You do not have the required role permission for this action."

    def has_permission(self, request, view) -> bool:
        if not IsStaffPortalUser().has_permission(request, view):
            return False

        required_code = getattr(view, "required_permission", None)
        permission_map = getattr(view, "permission_map", None)
        if permission_map and request.method in permission_map:
            required_code = permission_map[request.method]

        if not required_code:
            return False

        scope = user_has_permission(request.user, required_code)
        if not scope:
            return False

        request.rbac_scope = scope
        return True
