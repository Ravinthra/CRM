"""Tenant services: company provisioning, immutable audit log writer, and export storage."""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import os
from pathlib import Path

from django.conf import settings
from django.db import transaction

from apps.rbac.services import get_user_role_names, provision_company_roles
from apps.tenants.models import (
    AuditLog,
    Company,
    CompanySettings,
    MarketplaceWebhookEvent,
    MessageTemplate,
)


def _client_ip(request) -> str | None:
    if request is None:
        return None
    remote_addr = (request.META.get("REMOTE_ADDR") or "").strip()
    trusted_proxies = set(getattr(settings, "TRUSTED_PROXY_IPS", []) or [])
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded and remote_addr and remote_addr in trusted_proxies:
        hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
        for hop in reversed(hops):
            if hop not in trusted_proxies:
                return hop
        if hops:
            return hops[0]
    return remote_addr or None


def record_audit_event(
    *,
    company: Company | None,
    actor_user=None,
    actor_email: str = "",
    actor_role: str = "",
    portal_scope: str = "",
    action: str,
    module: str,
    target_type: str = "",
    target_id: str = "",
    reason: str = "",
    metadata: dict | None = None,
    request=None,
) -> AuditLog:
    """Persist an immutable AuditLog entry scoped to company_id."""
    if actor_user is not None:
        actor_email = actor_email or actor_user.email
        portal_scope = portal_scope or actor_user.portal_type
        if not actor_role:
            roles = get_user_role_names(actor_user)
            actor_role = ", ".join(roles) if roles else actor_user.portal_type
        if company is None and actor_user.company_id is not None:
            company = actor_user.company

    return AuditLog.objects.create(
        company=company,
        actor_user=actor_user,
        actor_email=actor_email,
        actor_role=actor_role[:60],
        portal_scope=portal_scope[:30],
        action=action,
        module=module,
        target_type=target_type,
        target_id=str(target_id) if target_id else "",
        reason=reason,
        metadata_json=metadata or {},
        ip_address=_client_ip(request),
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:255] if request else ""),
    )


DEFAULT_TEMPLATES = [
    (
        "email",
        "portal_link_update",
        "Portal Update Notification Link",
        "en",
        "{{company_name}} — Portal Update",
        "You have a new recruitment update. Sign in to the portal to view details: {{portal_url}}",
    ),
    (
        "whatsapp",
        "welcome_greeting",
        "Candidate Welcome (English)",
        "en",
        "",
        "Welcome to {{company_name}} Recruitment Assistant. Share your skills and CV to apply.",
    ),
    (
        "whatsapp",
        "welcome_greeting",
        "Candidate Welcome (Tamil)",
        "ta",
        "",
        "{{company_name}} வேலைவாய்ப்பு உதவியாளருக்கு வரவேற்கிறோம்.",
    ),
    (
        "whatsapp",
        "welcome_greeting",
        "Candidate Welcome (Hindi)",
        "hi",
        "",
        "{{company_name}} भर्ती सहायक में आपका स्वागत है।",
    ),
]


@transaction.atomic
def create_company_with_defaults(
    *,
    name: str,
    slug: str,
    company_type: str = Company.CompanyType.AGENCY,
    subscription_plan: str = Company.SubscriptionPlan.STARTER,
    subscription_status: str = Company.SubscriptionStatus.TRIAL,
    marketplace_subscription_id: str | None = None,
) -> tuple[Company, dict]:
    """Create a tenant Company along with default CompanySettings, 7 roles, and starter templates."""  # noqa: E501
    company, created = Company.objects.get_or_create(
        slug=slug,
        defaults={
            "name": name,
            "company_type": company_type,
            "subscription_plan": subscription_plan,
            "subscription_status": subscription_status,
            "marketplace_subscription_id": marketplace_subscription_id,
        },
    )
    CompanySettings.objects.get_or_create(company=company)
    roles = provision_company_roles(company)

    if created:
        for channel, code, tpl_name, lang, subject, body in DEFAULT_TEMPLATES:
            MessageTemplate.objects.get_or_create(
                company=company,
                channel=channel,
                code=code,
                language=lang,
                defaults={"name": tpl_name, "subject": subject, "body": body},
            )
    return company, roles


def verify_marketplace_signature(raw_body: bytes, signature_header: str) -> bool:
    """Verify HMAC-SHA256 signature on Microsoft Marketplace webhooks."""
    secret = os.getenv("MARKETPLACE_WEBHOOK_SECRET", "").strip()
    if not secret or "replace-with-" in secret:
        if getattr(settings, "TESTING_MODE", False):
            secret = "test-marketplace-webhook-secret"  # noqa: S105
        else:
            return False
    if not signature_header:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    provided = signature_header.replace("sha256=", "").strip()
    return hmac.compare_digest(expected, provided)


def process_marketplace_webhook(
    *,
    delivery_id: str,
    event_type: str,
    payload: dict,
    signature_verified: bool,
) -> tuple[MarketplaceWebhookEvent, bool]:
    """Idempotently ingest a verified Marketplace subscription webhook."""
    existing = MarketplaceWebhookEvent.objects.filter(delivery_id=delivery_id).first()
    if existing is not None:
        return existing, True

    sub_id = payload.get("subscription_id")
    company = (
        Company.objects.filter(marketplace_subscription_id=sub_id).first()
        if sub_id
        else None
    )
    event = MarketplaceWebhookEvent.objects.create(
        company=company,
        delivery_id=delivery_id,
        event_type=event_type,
        signature_verified=signature_verified,
        payload_json=payload,
        status="processed" if signature_verified else "rejected",
    )
    if signature_verified and company is not None and event_type in {
        "Subscribe",
        "ChangePlan",
        "Suspend",
        "Unsubscribe",
    }:
        if event_type == "Suspend":
            company.subscription_status = Company.SubscriptionStatus.SUSPENDED
        elif event_type == "Unsubscribe":
            company.subscription_status = Company.SubscriptionStatus.CANCELLED
        else:
            company.subscription_status = Company.SubscriptionStatus.ACTIVE
            if payload.get("plan_id"):
                company.subscription_plan = str(payload["plan_id"])[:30]
        company.save(update_fields=["subscription_status", "subscription_plan", "updated_at"])
        record_audit_event(
            company=company,
            actor_email="marketplace-webhook@system.invalid",
            actor_role="System",
            portal_scope="webhook",
            action=f"marketplace.{event_type.lower()}",
            module="subscription",
            target_type="Company",
            target_id=str(company.id),
            metadata={"delivery_id": delivery_id},
        )
    return event, False


def build_audit_csv_bytes(queryset) -> bytes:
    """Serialize tenant-scoped AuditLog rows safely into CSV bytes."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "timestamp",
            "company_id",
            "actor_email",
            "actor_role",
            "portal_scope",
            "module",
            "action",
            "target_type",
            "target_id",
            "reason",
            "ip_address",
        ]
    )
    for row in queryset.iterator():
        writer.writerow(
            [
                row.created_at.isoformat(),
                str(row.company_id or ""),
                row.actor_email,
                row.actor_role,
                row.portal_scope,
                row.module,
                row.action,
                row.target_type,
                row.target_id,
                row.reason,
                row.ip_address or "",
            ]
        )
    return buffer.getvalue().encode("utf-8")


def get_tenant_storage_root(company_id) -> Path:
    """Return private local storage root strictly segregated under company_id."""
    base = Path(getattr(settings, "LOCAL_STORAGE_ROOT", settings.BASE_DIR / "local_storage"))
    target = (base / str(company_id)).resolve()
    base_resolved = base.resolve()
    if base_resolved not in target.parents:
        raise ValueError("Invalid tenant storage path traversal attempt.")
    target.mkdir(parents=True, exist_ok=True)
    return target
