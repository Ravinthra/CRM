"""Dynamic DB-driven RBAC provisioning and runtime evaluation services."""

from __future__ import annotations

from django.db import transaction

from apps.rbac.catalog import DEFAULT_ROLE_PERMISSIONS, PERMISSION_CATALOG, ROLE_DESCRIPTIONS
from apps.rbac.models import Permission, PermissionScope, Role, RolePermission, UserRole

SCOPE_RANK: dict[str, int] = {
    PermissionScope.ASSIGNED.value: 1,
    PermissionScope.OWN.value: 2,
    PermissionScope.TEAM.value: 3,
    PermissionScope.ALL.value: 4,
}


def seed_permissions_catalog() -> dict[str, Permission]:
    """Ensure all canonical module.action Permission rows exist in the DB."""
    catalog: dict[str, Permission] = {}
    for module, action, description in PERMISSION_CATALOG:
        code = f"{module}.{action}"
        perm, _ = Permission.objects.get_or_create(
            code=code,
            defaults={"module": module, "action": action, "description": description},
        )
        catalog[code] = perm
    return catalog


@transaction.atomic
def provision_company_roles(company) -> dict[str, Role]:
    """Idempotently provision the 7 Brief Section 4A roles and permissions for a company."""
    catalog = seed_permissions_catalog()
    roles_by_name: dict[str, Role] = {}

    for role_name, perms_map in DEFAULT_ROLE_PERMISSIONS.items():
        role, _ = Role.objects.get_or_create(
            company=company,
            name=role_name,
            defaults={
                "is_system": True,
                "description": ROLE_DESCRIPTIONS.get(role_name, ""),
            },
        )
        roles_by_name[role_name] = role
        for code, scope in perms_map.items():
            perm = catalog[code]
            RolePermission.objects.get_or_create(
                role=role,
                permission=perm,
                defaults={"company": company, "scope": scope},
            )

    return roles_by_name


def get_user_effective_permissions(user) -> dict[str, str]:
    """Resolve user permissions dynamically from user_roles -> role_permissions -> permissions."""
    if not user or not getattr(user, "is_authenticated", False) or not user.is_active:
        return {}

    qs = (
        RolePermission.objects.filter(
            role__user_assignments__user=user,
            role__user_assignments__company_id=user.company_id,
            company_id=user.company_id,
        )
        .select_related("permission")
        .values_list("permission__code", "scope")
    )
    resolved: dict[str, str] = {}
    for code, scope in qs:
        existing = resolved.get(code)
        if existing is None or SCOPE_RANK.get(scope, 0) > SCOPE_RANK.get(existing, 0):
            resolved[code] = scope
    return resolved


def get_user_role_names(user) -> list[str]:
    if not user or not getattr(user, "is_authenticated", False):
        return []
    return list(
        UserRole.objects.filter(user=user, company_id=user.company_id)
        .select_related("role")
        .values_list("role__name", flat=True)
    )


def user_has_permission(user, permission_code: str) -> str | None:
    """Return the highest granted scope ('all'/'team'/'own'/'assigned') or None."""
    return get_user_effective_permissions(user).get(permission_code)
