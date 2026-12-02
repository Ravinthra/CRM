"""Tenant-scoped API views for Company, Users, Templates, Notifications, Audit, Exports, Webhooks."""  # noqa: E501

from __future__ import annotations

import json

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import PortalType, User
from apps.core.adapters import MarketplaceWebhookAdapter
from apps.rbac.permissions import HasDynamicRBACPermission, IsSuperAdminUser
from apps.tenants.models import (
    AuditLog,
    Company,
    MarketplaceWebhookEvent,
    MessageTemplate,
    Notification,
    TenantExportArtifact,
)
from apps.tenants.serializers import (
    AuditLogSerializer,
    CompanyDetailSerializer,
    MarketplaceWebhookPayloadSerializer,
    MessageTemplateSerializer,
    NotificationSerializer,
    SuperAdminCompanyCreateSerializer,
    SuperAdminMarketplaceEventsResponseSerializer,
    TenantExportArtifactSerializer,
    TenantUserCreateSerializer,
    TenantUserSerializer,
    TenantUserUpdateSerializer,
    assign_user_roles,
    validate_tenant_roles,
)
from apps.tenants.services import (
    build_audit_csv_bytes,
    create_company_with_defaults,
    get_tenant_storage_root,
    process_marketplace_webhook,
    record_audit_event,
    verify_marketplace_signature,
)
from apps.tenants.tasks import export_audit_logs_task


class CompanyDetailView(APIView):
    """Read or update the authenticated staff user's own company and settings."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "users_roles_settings.read",
        "PATCH": "users_roles_settings.update",
    }

    @extend_schema(
        tags=["Company & Settings"],
        summary="Get current company profile and settings",
        responses={200: CompanyDetailSerializer},
    )
    def get(self, request):
        company = Company.objects.select_related("settings").get(id=request.user.company_id)
        return Response(CompanyDetailSerializer(company).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Company & Settings"],
        summary="Update current company settings",
        request=CompanyDetailSerializer,
        responses={200: CompanyDetailSerializer},
    )
    def patch(self, request):
        company = Company.objects.select_related("settings").get(id=request.user.company_id)
        serializer = CompanyDetailSerializer(company, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        record_audit_event(
            company=company,
            actor_user=request.user,
            action="company.settings_updated",
            module="settings",
            target_type="Company",
            target_id=str(company.id),
            request=request,
        )
        return Response(CompanyDetailSerializer(updated).data, status=status.HTTP_200_OK)


class CompanyUsersListCreateView(APIView):
    """List or create users strictly within the authenticated staff user's company."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "users_roles_settings.read",
        "POST": "users_roles_settings.create",
    }

    @extend_schema(
        tags=["Users"],
        summary="List users in current company",
        responses={200: TenantUserSerializer(many=True)},
    )
    def get(self, request):
        users = (
            User.objects.filter(company_id=request.user.company_id)
            .prefetch_related("user_roles__role")
            .order_by("full_name", "email")
        )
        return Response(TenantUserSerializer(users, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Users"],
        summary="Create a Staff, Client, or Candidate user inside current company",
        request=TenantUserCreateSerializer,
        responses={201: TenantUserSerializer},
    )
    @transaction.atomic
    def post(self, request):
        serializer = TenantUserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        email = data["email"].strip().lower()
        portal_type = data["portal_type"]
        raw_password = data.get("password") or ""
        wants_setup_code = bool(data.get("issue_setup_code")) or (
            portal_type in {PortalType.STAFF, PortalType.CLIENT} and not raw_password
        )

        if User.objects.filter(
            company_id=request.user.company_id,
            email=email,
            portal_type=portal_type,
        ).exists():
            return Response(
                {"detail": "A user with this email and portal type already exists in your company."},  # noqa: E501
                status=status.HTTP_400_BAD_REQUEST,
            )

        roles = validate_tenant_roles(request.user.company_id, data.get("role_ids", []))
        user = User.objects.create_user(
            email=email,
            full_name=data["full_name"],
            password=raw_password or None,
            company=request.user.company,
            portal_type=portal_type,
            department=data.get("department", ""),
            phone=data.get("phone", ""),
        )
        if roles:
            assign_user_roles(user, roles, request.user)

        setup_handoff = None
        if wants_setup_code:
            from apps.accounts.services import issue_setup_code

            setup_handoff = issue_setup_code(user=user, issued_by=request.user, request=request)

        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="user.created",
            module="users",
            target_type="User",
            target_id=str(user.id),
            metadata={"portal_type": portal_type, "roles": [r.name for r in roles]},
            request=request,
        )
        payload = TenantUserSerializer(user).data
        if setup_handoff is not None:
            payload["setup_handoff"] = setup_handoff
        return Response(payload, status=status.HTTP_201_CREATED)


class CompanyUserSetupCodeView(APIView):
    """Admin: generate a fresh 24-hour direct setup code / QR for a Staff or Client user."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "users_roles_settings.update"

    @extend_schema(
        tags=["Users"],
        summary="Issue a fresh 24-hour direct setup code and QR for a user (never emailed)",
        request=None,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, user_id):
        from apps.accounts.services import issue_setup_code

        target = get_object_or_404(User, id=user_id, company_id=request.user.company_id)
        if target.portal_type not in {PortalType.STAFF, PortalType.CLIENT}:
            return Response(
                {"detail": "Direct setup codes are issued for Staff and Client accounts only."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        handoff = issue_setup_code(user=target, issued_by=request.user, request=request)
        return Response(handoff, status=status.HTTP_200_OK)


class CompanyUserDetailView(APIView):
    """Retrieve, update, or deactivate a user strictly inside current company."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "users_roles_settings.read",
        "PATCH": "users_roles_settings.update",
        "DELETE": "users_roles_settings.delete",
    }

    @extend_schema(
        tags=["Users"],
        summary="Get user detail inside current company",
        responses={200: TenantUserSerializer},
    )
    def get(self, request, user_id):
        target = get_object_or_404(User, id=user_id, company_id=request.user.company_id)
        return Response(TenantUserSerializer(target).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Users"],
        summary="Update user profile or role assignments inside current company",
        request=TenantUserUpdateSerializer,
        responses={200: TenantUserSerializer},
    )
    @transaction.atomic
    def patch(self, request, user_id):
        target = get_object_or_404(User, id=user_id, company_id=request.user.company_id)
        serializer = TenantUserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if "full_name" in data:
            target.full_name = data["full_name"].strip()
        if "department" in data:
            target.department = data["department"]
        if "is_active" in data:
            target.is_active = data["is_active"]
        if "phone" in data and data["phone"]:
            target.set_phone(data["phone"])
        target.save()

        if "role_ids" in data:
            roles = validate_tenant_roles(request.user.company_id, data["role_ids"])
            assign_user_roles(target, roles, request.user)

        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="user.updated",
            module="users",
            target_type="User",
            target_id=str(target.id),
            request=request,
        )
        return Response(TenantUserSerializer(target).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Users"],
        summary="Deactivate user inside current company",
        responses={204: None},
    )
    def delete(self, request, user_id):
        target = get_object_or_404(User, id=user_id, company_id=request.user.company_id)
        if target.id == request.user.id:
            return Response(
                {"detail": "You cannot deactivate your own active session account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target.is_active = False
        target.save(update_fields=["is_active", "updated_at"])
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="user.deactivated",
            module="users",
            target_type="User",
            target_id=str(target.id),
            request=request,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class TemplateListCreateView(APIView):
    """List or create company-scoped Email/SMS/WhatsApp templates."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "templates.read",
        "POST": "templates.create",
    }

    @extend_schema(
        tags=["Templates"],
        summary="List message templates for current company",
        parameters=[
            OpenApiParameter(name="channel", type=str, required=False),
            OpenApiParameter(name="language", type=str, required=False),
        ],
        responses={200: MessageTemplateSerializer(many=True)},
    )
    def get(self, request):
        qs = MessageTemplate.objects.filter(company_id=request.user.company_id)
        channel = request.query_params.get("channel")
        language = request.query_params.get("language")
        if channel:
            qs = qs.filter(channel=channel)
        if language:
            qs = qs.filter(language=language)
        return Response(MessageTemplateSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Templates"],
        summary="Create a message template for current company",
        request=MessageTemplateSerializer,
        responses={201: MessageTemplateSerializer},
    )
    def post(self, request):
        serializer = MessageTemplateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tpl = serializer.save(company=request.user.company)
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="template.created",
            module="templates",
            target_type="MessageTemplate",
            target_id=str(tpl.id),
            request=request,
        )
        return Response(MessageTemplateSerializer(tpl).data, status=status.HTTP_201_CREATED)


class TemplateDetailView(APIView):
    """Retrieve, update, or delete a template strictly inside current company."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "templates.read",
        "PATCH": "templates.update",
        "DELETE": "templates.delete",
    }

    @extend_schema(
        tags=["Templates"],
        summary="Get message template detail",
        responses={200: MessageTemplateSerializer},
    )
    def get(self, request, template_id):
        tpl = get_object_or_404(
            MessageTemplate,
            id=template_id,
            company_id=request.user.company_id,
        )
        return Response(MessageTemplateSerializer(tpl).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Templates"],
        summary="Update message template",
        request=MessageTemplateSerializer,
        responses={200: MessageTemplateSerializer},
    )
    def patch(self, request, template_id):
        tpl = get_object_or_404(
            MessageTemplate,
            id=template_id,
            company_id=request.user.company_id,
        )
        serializer = MessageTemplateSerializer(tpl, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="template.updated",
            module="templates",
            target_type="MessageTemplate",
            target_id=str(updated.id),
            request=request,
        )
        return Response(MessageTemplateSerializer(updated).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Templates"],
        summary="Delete message template",
        responses={204: None},
    )
    def delete(self, request, template_id):
        tpl = get_object_or_404(
            MessageTemplate,
            id=template_id,
            company_id=request.user.company_id,
        )
        tpl_id = str(tpl.id)
        tpl.delete()
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="template.deleted",
            module="templates",
            target_type="MessageTemplate",
            target_id=tpl_id,
            request=request,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class NotificationListView(APIView):
    """List tenant- and portal-scoped notifications for the authenticated user."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Notifications"],
        summary="List notifications for authenticated user within current company",
        responses={200: NotificationSerializer(many=True)},
    )
    def get(self, request):
        if request.user.company_id is None:
            return Response([], status=status.HTTP_200_OK)
        qs = Notification.objects.filter(
            company_id=request.user.company_id,
            portal_scope=request.user.portal_type,
        ).filter(recipient_user=request.user) | Notification.objects.filter(
            company_id=request.user.company_id,
            portal_scope=request.user.portal_type,
            recipient_user__isnull=True,
        )
        qs = qs.order_by("-created_at")[:50]
        return Response(NotificationSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class NotificationMarkReadView(APIView):
    """Mark a notification as read inside the user's own company."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Notifications"],
        summary="Mark a single notification as read",
        request=None,
        responses={200: NotificationSerializer},
    )
    def post(self, request, notification_id):
        notif = get_object_or_404(
            Notification,
            id=notification_id,
            company_id=request.user.company_id,
            portal_scope=request.user.portal_type,
        )
        if notif.recipient_user_id and notif.recipient_user_id != request.user.id:
            return Response(
                {"detail": "Cannot modify another user's notification."},
                status=status.HTTP_403_FORBIDDEN,
            )
        notif.is_read = True
        notif.read_at = timezone.now()
        notif.save(update_fields=["is_read", "read_at"])
        return Response(NotificationSerializer(notif).data, status=status.HTTP_200_OK)


class AuditLogListView(APIView):
    """List immutable AuditLog events strictly scoped to request.user.company_id."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "audit_logs.read"

    @extend_schema(
        tags=["Audit Logs"],
        summary="List company audit logs",
        parameters=[
            OpenApiParameter(name="module", type=str, required=False),
            OpenApiParameter(name="action", type=str, required=False),
            OpenApiParameter(name="actor_email", type=str, required=False),
        ],
        responses={200: AuditLogSerializer(many=True)},
    )
    def get(self, request):
        qs = AuditLog.objects.filter(company_id=request.user.company_id)
        module = request.query_params.get("module")
        action = request.query_params.get("action")
        actor_email = request.query_params.get("actor_email")
        if module:
            qs = qs.filter(module__icontains=module)
        if action:
            qs = qs.filter(action__icontains=action)
        if actor_email:
            qs = qs.filter(actor_email__icontains=actor_email)
        return Response(AuditLogSerializer(qs[:200], many=True).data, status=status.HTTP_200_OK)


class AuditLogExportCSVView(APIView):
    """Export company audit logs as CSV strictly bounded by request.user.company_id."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "audit_logs.export"

    @extend_schema(
        tags=["Audit Logs"],
        summary="Download CSV export of current company audit logs",
        responses={200: {"type": "string", "format": "binary"}},
    )
    def get(self, request):
        qs = AuditLog.objects.filter(company_id=request.user.company_id).order_by("-created_at")
        csv_bytes = build_audit_csv_bytes(qs)
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="audit_logs.exported",
            module="audit_logs",
            metadata={"row_count": qs.count()},
            request=request,
        )
        response = HttpResponse(csv_bytes, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="audit_logs_{request.user.company.slug}.csv"'
        )
        return response


class AuditLogAsyncExportView(APIView):
    """Trigger background Celery audit export strictly scoped to current company."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "audit_logs.export"

    @extend_schema(
        tags=["Audit Logs"],
        summary="Queue background tenant-scoped CSV export via Celery",
        request=None,
        responses={202: TenantExportArtifactSerializer},
    )
    def post(self, request):
        artifact = TenantExportArtifact.objects.create(
            company=request.user.company,
            requested_by=request.user,
            export_type="audit_logs_csv",
        )
        export_audit_logs_task.delay(
            company_id=str(request.user.company_id),
            requested_by_user_id=str(request.user.id),
            export_id=str(artifact.id),
        )
        artifact.refresh_from_db()
        return Response(
            TenantExportArtifactSerializer(artifact).data,
            status=status.HTTP_202_ACCEPTED,
        )


class ExportArtifactDownloadView(APIView):
    """Download a completed tenant export artifact with strict company_id isolation."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "audit_logs.export"

    @extend_schema(
        tags=["Audit Logs"],
        summary="Download generated export artifact belonging to current company",
        responses={200: {"type": "string", "format": "binary"}},
    )
    def get(self, request, export_id):
        artifact = get_object_or_404(
            TenantExportArtifact,
            id=export_id,
            company_id=request.user.company_id,
        )
        if artifact.status != TenantExportArtifact.Status.COMPLETED or not artifact.file_rel_path:
            return Response(
                {"detail": "Export artifact is not ready."},
                status=status.HTTP_409_CONFLICT,
            )
        tenant_root = get_tenant_storage_root(request.user.company_id)
        expected_prefix = f"{request.user.company_id}/"
        if not artifact.file_rel_path.startswith(expected_prefix):
            return Response(
                {"detail": "Invalid tenant file path."},
                status=status.HTTP_403_FORBIDDEN,
            )
        rel_inside_tenant = artifact.file_rel_path[len(expected_prefix) :]
        target_path = (tenant_root / rel_inside_tenant).resolve()
        if tenant_root not in target_path.parents or not target_path.exists():
            return Response({"detail": "Export file not found."}, status=status.HTTP_404_NOT_FOUND)

        response = HttpResponse(target_path.read_bytes(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="export_{artifact.id}.csv"'
        return response


class MarketplaceWebhookView(APIView):
    """Microsoft Marketplace webhook endpoint with HMAC verification and delivery idempotency."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Webhooks"],
        summary="Receive Microsoft Marketplace subscription lifecycle webhook",
        request=MarketplaceWebhookPayloadSerializer,
        responses={200: {"type": "object", "properties": {"status": {"type": "string"}}}},
        auth=[],
    )
    def post(self, request):
        raw_body = request.body or b""
        signature = request.META.get("HTTP_X_MARKETPLACE_SIGNATURE", "")
        sig_ok = verify_marketplace_signature(raw_body, signature)

        try:
            payload = json.loads(raw_body.decode("utf-8")) if raw_body else request.data
        except json.JSONDecodeError:
            return Response({"detail": "Invalid JSON payload."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = MarketplaceWebhookPayloadSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if not sig_ok:
            record_audit_event(
                company=None,
                actor_email="marketplace-webhook@system.invalid",
                actor_role="System",
                portal_scope="webhook",
                action="marketplace.signature_rejected",
                module="subscription",
                target_type="MarketplaceWebhookEvent",
                target_id=data["delivery_id"],
                metadata={"event_type": data["event_type"]},
                request=request,
            )
            return Response(
                {"detail": "Invalid webhook signature."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        event, is_duplicate = process_marketplace_webhook(
            delivery_id=data["delivery_id"],
            event_type=data["event_type"],
            payload=data,
            signature_verified=True,
        )
        return Response(
            {
                "status": "ignored_duplicate" if is_duplicate else event.status,
                "delivery_id": event.delivery_id,
            },
            status=status.HTTP_200_OK,
        )


class SuperAdminCompanyListCreateView(APIView):
    """Platform Super Admin tenant provisioning (distinct from tenant Admins)."""

    permission_classes = [IsSuperAdminUser]

    @extend_schema(
        tags=["Super Admin"],
        summary="List all provisioned tenant companies (Super Admin only)",
        responses={200: CompanyDetailSerializer(many=True)},
    )
    def get(self, request):
        companies = Company.objects.select_related("settings").order_by("name")
        return Response(
            CompanyDetailSerializer(companies, many=True).data,
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=["Super Admin"],
        summary="Provision a new company tenant with initial Admin user (Super Admin only)",
        request=SuperAdminCompanyCreateSerializer,
        responses={201: CompanyDetailSerializer},
    )
    @transaction.atomic
    def post(self, request):
        serializer = SuperAdminCompanyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if Company.objects.filter(slug=data["slug"]).exists():
            return Response(
                {"slug": ["A company with this slug already exists."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        company, roles = create_company_with_defaults(
            name=data["name"],
            slug=data["slug"],
            company_type=data["company_type"],
            subscription_plan=data["subscription_plan"],
        )
        admin_user = User.objects.create_user(
            email=data["admin_email"],
            full_name=data["admin_full_name"],
            password=data["admin_password"],
            company=company,
            portal_type=PortalType.STAFF,
        )
        assign_user_roles(admin_user, [roles["Admin"]], request.user)
        record_audit_event(
            company=company,
            actor_user=request.user,
            action="company.provisioned",
            module="tenants",
            target_type="Company",
            target_id=str(company.id),
            request=request,
        )
        return Response(CompanyDetailSerializer(company).data, status=status.HTTP_201_CREATED)


class SuperAdminMarketplaceEventListView(APIView):
    """Platform Super Admin inspection of Microsoft Marketplace fulfillment webhook deliveries."""

    permission_classes = [IsSuperAdminUser]

    @extend_schema(
        tags=["Super Admin"],
        summary="List Microsoft Marketplace webhook audit trail (Super Admin only)",
        responses={200: SuperAdminMarketplaceEventsResponseSerializer},
    )
    def get(self, request):
        events = MarketplaceWebhookEvent.objects.select_related("company").all()[:50]
        serializer = SuperAdminMarketplaceEventsResponseSerializer(
            {
                "adapter_status": MarketplaceWebhookAdapter().get_status().to_dict(),
                "events": events,
            }
        )
        return Response(serializer.data, status=status.HTTP_200_OK)
