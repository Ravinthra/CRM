"""Dynamic RBAC views: permissions catalog, company roles, and live role_permissions matrix."""

from __future__ import annotations

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.rbac.models import Permission, Role, RolePermission
from apps.rbac.permissions import HasDynamicRBACPermission
from apps.rbac.serializers import (
    PermissionSerializer,
    RoleCreateSerializer,
    RolePermissionsUpdateSerializer,
    RoleSerializer,
)
from apps.rbac.services import seed_permissions_catalog
from apps.tenants.services import record_audit_event


class PermissionCatalogView(APIView):
    """List global permission catalog (requires users_roles_settings.read)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "users_roles_settings.read"

    @extend_schema(
        tags=["RBAC"],
        summary="List available RBAC permissions",
        responses={200: PermissionSerializer(many=True)},
    )
    def get(self, request):
        seed_permissions_catalog()
        qs = Permission.objects.all().order_by("module", "action")
        return Response(PermissionSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class RoleListCreateView(APIView):
    """List or create tenant-scoped roles."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "users_roles_settings.read",
        "POST": "users_roles_settings.create",
    }

    @extend_schema(
        tags=["RBAC"],
        summary="List roles and permissions for current company",
        responses={200: RoleSerializer(many=True)},
    )
    def get(self, request):
        roles = (
            Role.objects.filter(company_id=request.user.company_id)
            .prefetch_related("role_permissions__permission")
            .order_by("name")
        )
        return Response(RoleSerializer(roles, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["RBAC"],
        summary="Create custom role in current company",
        request=RoleCreateSerializer,
        responses={201: RoleSerializer},
    )
    def post(self, request):
        serializer = RoleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        name = serializer.validated_data["name"].strip()
        if Role.objects.filter(company_id=request.user.company_id, name__iexact=name).exists():
            return Response(
                {"detail": "A role with this name already exists in your company."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        role = Role.objects.create(
            company=request.user.company,
            name=name,
            is_system=False,
            description=serializer.validated_data.get("description", ""),
        )
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="rbac.role_created",
            module="rbac",
            target_type="Role",
            target_id=str(role.id),
            metadata={"role_name": role.name},
            request=request,
        )
        return Response(RoleSerializer(role).data, status=status.HTTP_201_CREATED)


class RolePermissionsUpdateView(APIView):
    """Replace role_permissions for a company role dynamically."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "users_roles_settings.update"

    @extend_schema(
        tags=["RBAC"],
        summary="Update permissions and scopes for a role in current company",
        request=RolePermissionsUpdateSerializer,
        responses={200: RoleSerializer},
    )
    @transaction.atomic
    def put(self, request, role_id):
        role = get_object_or_404(Role, id=role_id, company_id=request.user.company_id)
        serializer = RolePermissionsUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        catalog = {p.code: p for p in Permission.objects.all()}
        assignments = serializer.validated_data["assignments"]

        unknown = [
            item["permission_code"]
            for item in assignments
            if item["permission_code"] not in catalog
        ]
        if unknown:
            return Response(
                {"detail": f"Unknown permission codes: {', '.join(unknown)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        RolePermission.objects.filter(role=role, company_id=request.user.company_id).delete()
        new_rows = [
            RolePermission(
                company=request.user.company,
                role=role,
                permission=catalog[item["permission_code"]],
                scope=item["scope"],
            )
            for item in assignments
        ]
        RolePermission.objects.bulk_create(new_rows)

        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="rbac.role_permissions_updated",
            module="rbac",
            target_type="Role",
            target_id=str(role.id),
            reason=serializer.validated_data.get("reason", ""),
            metadata={
                "role_name": role.name,
                "permission_count": len(new_rows),
            },
            request=request,
        )

        refreshed = Role.objects.prefetch_related("role_permissions__permission").get(id=role.id)
        return Response(RoleSerializer(refreshed).data, status=status.HTTP_200_OK)
