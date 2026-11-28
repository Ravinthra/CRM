"""Dynamic RBAC models matching Brief Section 4A: roles, permissions, role_permissions, user_roles."""  # noqa: E501

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TimeStampedModel


class PermissionScope(models.TextChoices):
    ALL = "all", "All Company Records"
    TEAM = "team", "Team / Department Records"
    OWN = "own", "Own Created Records"
    ASSIGNED = "assigned", "Assigned Records Only"


class Role(TimeStampedModel):
    """Per-company role table (plus platform Super Admin with company=None)."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="roles",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=80)
    is_system = models.BooleanField(default=True)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "roles"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="uq_role_company_name"),
        ]

    def __str__(self) -> str:
        scope = self.company.slug if self.company_id else "platform"
        return f"{self.name} ({scope})"


class Permission(TimeStampedModel):
    """Global catalog of module + action capabilities (e.g. offers.approve)."""

    module = models.CharField(max_length=60, db_index=True)
    action = models.CharField(max_length=40, db_index=True)
    code = models.CharField(max_length=120, unique=True)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "permissions"
        ordering = ["module", "action"]
        constraints = [
            models.UniqueConstraint(
                fields=["module", "action"],
                name="uq_permission_module_action",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f"{self.module}.{self.action}"
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.code


class RolePermission(TimeStampedModel):
    """Dynamic role-to-permission assignment with data scope (all/team/own/assigned)."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="role_permissions",
        null=True,
        blank=True,
    )
    role = models.ForeignKey(
        Role,
        on_delete=models.CASCADE,
        related_name="role_permissions",
    )
    permission = models.ForeignKey(
        Permission,
        on_delete=models.CASCADE,
        related_name="role_assignments",
    )
    scope = models.CharField(
        max_length=20,
        choices=PermissionScope.choices,
        default=PermissionScope.ALL,
    )

    class Meta:
        db_table = "role_permissions"
        constraints = [
            models.UniqueConstraint(fields=["role", "permission"], name="uq_role_permission"),
        ]
        indexes = [
            models.Index(fields=["company", "role"]),
        ]

    def clean(self) -> None:
        if self.role_id and self.role.company_id != self.company_id:
            raise ValidationError("RolePermission.company_id must match Role.company_id.")


class UserRole(TimeStampedModel):
    """Assignment of a company-scoped role to a user within the same company."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="user_roles",
        null=True,
        blank=True,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="user_roles",
    )
    role = models.ForeignKey(
        Role,
        on_delete=models.CASCADE,
        related_name="user_assignments",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_user_roles",
    )

    class Meta:
        db_table = "user_roles"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "role", "company"],
                name="uq_user_role_company",
            )
        ]

    def clean(self) -> None:
        if self.user_id and self.user.company_id != self.company_id:
            raise ValidationError("UserRole.company_id must match User.company_id.")
        if self.role_id and self.role.company_id != self.company_id:
            raise ValidationError("UserRole.company_id must match Role.company_id.")
