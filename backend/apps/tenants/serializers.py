"""Serializers for Company settings, Users, Templates, Notifications, Audit Logs, and Exports."""

from __future__ import annotations

from rest_framework import serializers

from apps.accounts.models import PortalType, User
from apps.core.crypto import normalize_indian_phone
from apps.rbac.models import Role, UserRole
from apps.rbac.services import get_user_role_names
from apps.tenants.models import (
    AuditLog,
    Company,
    CompanySettings,
    MessageTemplate,
    Notification,
    TenantExportArtifact,
)


class CompanySettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanySettings
        fields = [
            "timezone",
            "blind_screening_default",
            "recording_retention_days",
            "offer_validity_days",
            "proctoring_strike_action",
            "screening_weights_json",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]

    def validate_recording_retention_days(self, value: int) -> int:
        if value < 1 or value > 3650:
            raise serializers.ValidationError("Retention days must be between 1 and 3650.")
        return value

    def validate_offer_validity_days(self, value: int) -> int:
        if value < 1 or value > 90:
            raise serializers.ValidationError("Offer validity days must be between 1 and 90.")
        return value

    def validate_screening_weights_json(self, value: dict) -> dict:
        required = {
            "skills",
            "experience",
            "projects",
            "qualification",
            "other_requirements",
        }
        if not isinstance(value, dict) or set(value.keys()) != required:
            raise serializers.ValidationError(
                "Weights must include skills, experience, projects, qualification, and "
                "other_requirements."
            )
        try:
            parsed = {k: int(v) for k, v in value.items()}
        except (TypeError, ValueError) as exc:
            raise serializers.ValidationError("All weights must be integers.") from exc
        if any(v < 0 for v in parsed.values()) or sum(parsed.values()) != 100:
            raise serializers.ValidationError("Screening weights must be non-negative and sum to 100.")  # noqa: E501
        return parsed


class CompanyDetailSerializer(serializers.ModelSerializer):
    settings = CompanySettingsSerializer()

    class Meta:
        model = Company
        fields = [
            "id",
            "name",
            "slug",
            "company_type",
            "subscription_plan",
            "subscription_status",
            "marketplace_subscription_id",
            "is_active",
            "settings",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "slug",
            "subscription_plan",
            "subscription_status",
            "marketplace_subscription_id",
            "is_active",
            "created_at",
        ]

    def update(self, instance: Company, validated_data: dict) -> Company:
        settings_data = validated_data.pop("settings", None)
        if "name" in validated_data:
            instance.name = validated_data["name"]
        if "company_type" in validated_data:
            instance.company_type = validated_data["company_type"]
        instance.save()

        if settings_data:
            cfg = instance.settings
            for key, val in settings_data.items():
                setattr(cfg, key, val)
            cfg.full_clean()
            cfg.save()
        return instance


class SuperAdminCompanyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    slug = serializers.SlugField(max_length=100)
    company_type = serializers.ChoiceField(
        choices=Company.CompanyType.choices,
        default=Company.CompanyType.AGENCY,
    )
    subscription_plan = serializers.ChoiceField(
        choices=Company.SubscriptionPlan.choices,
        default=Company.SubscriptionPlan.STARTER,
    )
    admin_email = serializers.EmailField()
    admin_full_name = serializers.CharField(max_length=160)
    admin_password = serializers.CharField(min_length=10, write_only=True)


class TenantUserSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    phone_masked = serializers.SerializerMethodField()
    passkey_count = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "portal_type",
            "department",
            "phone_masked",
            "totp_enabled",
            "passkey_count",
            "is_active",
            "roles",
            "created_at",
        ]

    def get_roles(self, obj: User) -> list[str]:
        return get_user_role_names(obj)

    def get_phone_masked(self, obj: User) -> str:
        return obj.get_phone_masked()

    def get_passkey_count(self, obj: User) -> int:
        return obj.passkeys.filter(is_active=True).count()


class TenantUserCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=160)
    portal_type = serializers.ChoiceField(
        choices=[PortalType.STAFF, PortalType.CLIENT, PortalType.CANDIDATE],
        default=PortalType.STAFF,
    )
    password = serializers.CharField(
        required=False,
        allow_blank=True,
        min_length=10,
        write_only=True,
    )
    issue_setup_code = serializers.BooleanField(required=False, default=False)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=32)
    department = serializers.CharField(required=False, allow_blank=True, max_length=100)
    role_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=list,
    )

    def validate_phone(self, value: str) -> str:
        if not value:
            return ""
        return normalize_indian_phone(value)


class TenantUserUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(required=False, max_length=160)
    department = serializers.CharField(required=False, allow_blank=True, max_length=100)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=32)
    is_active = serializers.BooleanField(required=False)
    role_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
    )

    def validate_phone(self, value: str) -> str:
        if not value:
            return ""
        return normalize_indian_phone(value)


class MessageTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = MessageTemplate
        fields = [
            "id",
            "channel",
            "code",
            "name",
            "language",
            "subject",
            "body",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "portal_scope",
            "title",
            "message",
            "channel",
            "is_read",
            "read_at",
            "created_at",
        ]
        read_only_fields = fields


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = [
            "id",
            "company_id",
            "actor_email",
            "actor_role",
            "portal_scope",
            "action",
            "module",
            "target_type",
            "target_id",
            "reason",
            "metadata_json",
            "ip_address",
            "created_at",
        ]
        read_only_fields = fields


class TenantExportArtifactSerializer(serializers.ModelSerializer):
    class Meta:
        model = TenantExportArtifact
        fields = [
            "id",
            "export_type",
            "row_count",
            "status",
            "created_at",
            "completed_at",
        ]
        read_only_fields = fields


class MarketplaceWebhookPayloadSerializer(serializers.Serializer):
    delivery_id = serializers.CharField(max_length=120)
    event_type = serializers.CharField(max_length=80)
    subscription_id = serializers.CharField(required=False, allow_blank=True, max_length=120)
    plan_id = serializers.CharField(required=False, allow_blank=True, max_length=30)


class MarketplaceWebhookEventSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    company_id = serializers.UUIDField(allow_null=True)
    company_slug = serializers.CharField(source="company.slug", allow_null=True, default=None)
    delivery_id = serializers.CharField()
    event_type = serializers.CharField()
    signature_verified = serializers.BooleanField()
    status = serializers.CharField()
    subscription_id = serializers.SerializerMethodField()
    plan_id = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField()

    def get_subscription_id(self, obj) -> str:
        return str((obj.payload_json or {}).get("subscription_id", ""))

    def get_plan_id(self, obj) -> str:
        return str((obj.payload_json or {}).get("plan_id", ""))


class SuperAdminMarketplaceEventsResponseSerializer(serializers.Serializer):
    adapter_status = serializers.DictField()
    events = MarketplaceWebhookEventSerializer(many=True)


def validate_tenant_roles(company_id, role_ids: list) -> list[Role]:
    """Reject any role UUID that does not strictly belong to the actor's company."""
    roles = list(Role.objects.filter(id__in=role_ids, company_id=company_id))
    if len(roles) != len(set(role_ids)):
        raise serializers.ValidationError(
            {"role_ids": "One or more role_ids do not belong to your company."}
        )
    return roles


def assign_user_roles(user: User, roles: list[Role], assigned_by: User | None) -> None:
    """Replace company-scoped UserRole rows after strict tenant verification."""
    UserRole.objects.filter(user=user, company_id=user.company_id).delete()
    UserRole.objects.bulk_create(
        [
            UserRole(
                company=user.company,
                user=user,
                role=role,
                assigned_by=assigned_by,
            )
            for role in roles
        ]
    )
