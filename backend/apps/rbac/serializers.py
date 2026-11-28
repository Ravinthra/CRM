"""Serializers for dynamic RBAC roles, permissions, and assignments."""

from __future__ import annotations

from rest_framework import serializers

from apps.rbac.models import Permission, PermissionScope, Role, RolePermission


class PermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Permission
        fields = ["id", "module", "action", "code", "description"]


class RolePermissionEntrySerializer(serializers.ModelSerializer):
    permission_code = serializers.CharField(source="permission.code", read_only=True)
    module = serializers.CharField(source="permission.module", read_only=True)
    action = serializers.CharField(source="permission.action", read_only=True)

    class Meta:
        model = RolePermission
        fields = ["id", "permission_id", "permission_code", "module", "action", "scope"]


class RoleSerializer(serializers.ModelSerializer):
    permissions = RolePermissionEntrySerializer(
        source="role_permissions",
        many=True,
        read_only=True,
    )

    class Meta:
        model = Role
        fields = ["id", "name", "is_system", "description", "permissions", "created_at"]
        read_only_fields = ["id", "is_system", "created_at"]


class RoleCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    description = serializers.CharField(required=False, allow_blank=True, max_length=255)


class RolePermissionMutationItemSerializer(serializers.Serializer):
    permission_code = serializers.CharField()
    scope = serializers.ChoiceField(choices=PermissionScope.choices)


class RolePermissionsUpdateSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    assignments = RolePermissionMutationItemSerializer(many=True)
