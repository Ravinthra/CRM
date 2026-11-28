"""Serializers for Staff JWT login, Client/Candidate OTP flows, and portal summaries."""

from __future__ import annotations

from rest_framework import serializers

from apps.accounts.models import ConsentRecord, PortalType, User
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

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "portal_type",
            "department",
            "phone_masked",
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


class StaffLoginRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    company_slug = serializers.SlugField(required=False, allow_blank=True)


class AuthTokenResponseSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()
    portal_scope = serializers.ChoiceField(choices=PortalType.choices)
    user = AuthenticatedUserSerializer()


class LogoutRequestSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class OTPRequestSerializer(serializers.Serializer):
    company_slug = serializers.SlugField()
    email = serializers.EmailField()
    full_name = serializers.CharField(required=False, allow_blank=True, max_length=160)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=32)


class OTPRequestResponseSerializer(serializers.Serializer):
    detail = serializers.CharField()
    expires_in_seconds = serializers.IntegerField()


class OTPVerifySerializer(serializers.Serializer):
    company_slug = serializers.SlugField()
    email = serializers.EmailField()
    otp = serializers.RegexField(regex=r"^\d{6}$")
    consent_accepted = serializers.BooleanField(required=False, default=False)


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
