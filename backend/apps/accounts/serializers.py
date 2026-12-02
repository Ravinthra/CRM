"""Serializers for Password + Passkey + TOTP + Setup Code auth and portal summaries."""

from __future__ import annotations

from rest_framework import serializers

from apps.accounts.models import ConsentRecord, PasskeyCredential, PortalType, User
from apps.rbac.services import get_user_effective_permissions, get_user_role_names


class CompanySummarySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    slug = serializers.CharField()
    company_type = serializers.CharField()
    subscription_plan = serializers.CharField()
    subscription_status = serializers.CharField()


class AuthenticatedUserSerializer(serializers.ModelSerializer):
    company = CompanySummarySerializer(read_only=True)
    roles = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    phone_masked = serializers.SerializerMethodField()
    passkey_count = serializers.SerializerMethodField()
    mfa_enrolled = serializers.SerializerMethodField()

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
            "mfa_enrolled",
            "is_active",
            "company",
            "roles",
            "permissions",
        ]

    def get_roles(self, obj: User) -> list[str]:
        return get_user_role_names(obj)

    def get_permissions(self, obj: User) -> dict[str, str]:
        return get_user_effective_permissions(obj)

    def get_phone_masked(self, obj: User) -> str:
        return obj.get_phone_masked()

    def get_passkey_count(self, obj: User) -> int:
        return obj.passkeys.filter(is_active=True).count()

    def get_mfa_enrolled(self, obj: User) -> bool:
        return bool(obj.totp_enabled or obj.passkeys.filter(is_active=True).exists())


class StaffLoginRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    company_slug = serializers.SlugField(required=False, allow_blank=True)
    totp_code = serializers.CharField(required=False, allow_blank=True, max_length=12)


class PortalPasswordLoginSerializer(serializers.Serializer):
    company_slug = serializers.SlugField()
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    totp_code = serializers.CharField(required=False, allow_blank=True, max_length=12)
    consent_accepted = serializers.BooleanField(required=False, default=False)


class CandidateRegisterSerializer(serializers.Serializer):
    company_slug = serializers.SlugField()
    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=160)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=32)
    password = serializers.CharField(write_only=True, trim_whitespace=False, min_length=10)
    consent_accepted = serializers.BooleanField()


class SetupCodeRedeemSerializer(serializers.Serializer):
    company_slug = serializers.SlugField(required=False, allow_blank=True)
    email = serializers.EmailField()
    portal_scope = serializers.ChoiceField(
        choices=[
            (PortalType.STAFF, "Staff"),
            (PortalType.CLIENT, "Client"),
            (PortalType.SUPER_ADMIN, "Super Admin"),
        ],
        default=PortalType.STAFF,
    )
    setup_code = serializers.CharField(max_length=32)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, min_length=10)


class AuthTokenResponseSerializer(serializers.Serializer):
    access = serializers.CharField(required=False)
    refresh = serializers.CharField(required=False)
    portal_scope = serializers.ChoiceField(choices=PortalType.choices)
    user = AuthenticatedUserSerializer(required=False)
    mfa_required = serializers.BooleanField(required=False, default=False)
    mfa_token = serializers.CharField(required=False)
    mfa_methods = serializers.ListField(child=serializers.CharField(), required=False)


class LogoutRequestSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class PasskeyCredentialSerializer(serializers.ModelSerializer):
    class Meta:
        model = PasskeyCredential
        fields = ["id", "device_label", "transports_json", "last_used_at", "created_at"]


class PasskeyRegisterVerifySerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    credential = serializers.JSONField()
    device_label = serializers.CharField(required=False, allow_blank=True, max_length=160)


class PasskeyLoginOptionsSerializer(serializers.Serializer):
    mfa_token = serializers.CharField(required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    company_slug = serializers.SlugField(required=False, allow_blank=True)
    portal_scope = serializers.ChoiceField(
        choices=PortalType.choices,
        required=False,
        default=PortalType.STAFF,
    )


class PasskeyLoginVerifySerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    credential = serializers.JSONField()
    consent_accepted = serializers.BooleanField(required=False, default=False)


class TOTPCodeSerializer(serializers.Serializer):
    code = serializers.RegexField(regex=r"^\d{6}$")


class TOTPLoginVerifySerializer(serializers.Serializer):
    mfa_token = serializers.CharField(required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    company_slug = serializers.SlugField(required=False, allow_blank=True)
    portal_scope = serializers.ChoiceField(
        choices=PortalType.choices,
        required=False,
        default=PortalType.STAFF,
    )
    code = serializers.RegexField(regex=r"^\d{6}$")


class ConsentRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsentRecord
        fields = ["id", "consent_type", "accepted", "policy_version", "created_at"]
        read_only_fields = ["id", "created_at"]


class ConsentSubmitSerializer(serializers.Serializer):
    consent_type = serializers.ChoiceField(choices=ConsentRecord.ConsentType.choices)
    accepted = serializers.BooleanField()
    policy_version = serializers.CharField(required=False, default="dpdp-2023-v1", max_length=40)


class PortalSummarySerializer(serializers.Serializer):
    portal_scope = serializers.CharField()
    user = AuthenticatedUserSerializer()
    company = CompanySummarySerializer()
    consents = ConsentRecordSerializer(many=True, required=False)
    phase_note = serializers.CharField()
