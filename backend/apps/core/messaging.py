"""Messaging service foundation (Brevo links-only Email & inbound-first WhatsApp Cloud API).

Zero OTP, zero SMS, and zero passwords may ever pass through outbound channels.
Records redacted MessageDispatchLog rows per company.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from uuid import uuid4

from django.conf import settings

from apps.core.adapters import BrevoEmailAdapter, IntegrationMode, WhatsAppCloudAdapter
from apps.tenants.models import Company, MessageDispatchLog

_PROHIBITED_OUTBOUND_PATTERNS = (
    re.compile(r"\bone[- ]time\s+(?:verification\s+)?code\b", re.IGNORECASE),
    re.compile(r"\bverification\s+otp\b", re.IGNORECASE),
    re.compile(r"\byour\s+(?:otp|password|setup\s*code)\s+(?:is|:)\b", re.IGNORECASE),
    re.compile(r"\botp\s*[:=]\s*\d{4,8}\b", re.IGNORECASE),
)
_PROHIBITED_META_KEYS = frozenset({"otp", "otp_code", "password", "setup_code"})


def _mask_email(email: str) -> str:
    local, _, domain = (email or "").partition("@")
    if not local or not domain:
        return "***"
    prefix = local[:2] if len(local) > 2 else local[:1]
    return f"{prefix}***@{domain}"


_SENSITIVE_KEYS = frozenset(
    {
        "otp",
        "otp_code",
        "password",
        "passcode",
        "secret",
        "access_token",
        "refresh_token",
        "authorization",
        "token",
        "setup_code",
        "api_key",
    }
)


def redact_sensitive_payload(value, *, include_otp: bool = True):
    """Recursively redact secret/OTP/token fields before test capture or logging."""
    keys = _SENSITIVE_KEYS if include_otp else (_SENSITIVE_KEYS - {"otp", "otp_code"})
    if isinstance(value, dict):
        return {
            k: (
                "[REDACTED]"
                if str(k).lower() in keys
                else redact_sensitive_payload(v, include_otp=include_otp)
            )
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive_payload(item, include_otp=include_otp) for item in value]
    return value


def write_dev_mock_mailbox(recipient: str, subject: str, payload: dict) -> None:
    """Write simulated email ONLY when DEBUG=True and MOCK_MAILBOX_FILE is explicitly set."""
    mailbox_path = os.getenv("MOCK_MAILBOX_FILE", "").strip()
    if not (getattr(settings, "DEBUG", False) and mailbox_path):
        return
    path = Path(mailbox_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    if path.exists():
        try:
            records = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            records = []
    safe_payload = redact_sensitive_payload(payload)
    records.append({"to": _mask_email(recipient), "subject": subject, **safe_payload})
    path.write_text(json.dumps(records[-50:], indent=2), encoding="utf-8")


# In-process test capture buffer (never exposed via HTTP)
TEST_OUTBOX: list[dict] = []


def _walk_prohibited_keys(value) -> str | None:
    if isinstance(value, dict):
        for k, v in value.items():
            if str(k).lower() in _PROHIBITED_META_KEYS:
                return str(k)
            nested_hit = _walk_prohibited_keys(v)
            if nested_hit:
                return nested_hit
    elif isinstance(value, (list, tuple)):
        for item in value:
            nested_hit = _walk_prohibited_keys(item)
            if nested_hit:
                return nested_hit
    return None


def _assert_no_prohibited_secrets(*, subject: str, body: str, metadata: dict | None) -> None:
    """Enforce Brief Sec 3A/6.5: no OTPs, setup codes, or passwords via email/WhatsApp."""
    combined = f"{subject}\n{body}"
    for pattern in _PROHIBITED_OUTBOUND_PATTERNS:
        if pattern.search(combined):
            raise ValueError(
                "Prohibited OTP, setup code, or password detected in outbound message payload."
            )
    if metadata:
        hit = _walk_prohibited_keys(metadata)
        if hit:
            raise ValueError(
                f"Prohibited sensitive key '{hit}' in outbound message metadata."
            )


def dispatch_message(
    *,
    company: Company,
    channel: str,
    recipient: str,
    subject: str = "",
    body: str = "",
    template_code: str = "",
    idempotency_key: str | None = None,
    metadata: dict | None = None,
) -> MessageDispatchLog:
    """Dispatch message via Brevo (links only) or WhatsApp and record redacted audit trail."""
    _assert_no_prohibited_secrets(subject=subject, body=body, metadata=metadata)

    key = idempotency_key or f"{company.id}:{channel}:{uuid4()}"
    existing = MessageDispatchLog.objects.filter(idempotency_key=key).first()
    if existing is not None:
        return existing

    if channel == "email":
        mode = BrevoEmailAdapter().get_status().effective_mode
        masked = _mask_email(recipient)
    elif channel == "whatsapp":
        mode = WhatsAppCloudAdapter().get_status().effective_mode
        masked = f"***{recipient[-4:]}" if len(recipient) >= 4 else "***"
    else:
        raise ValueError(f"Unsupported or prohibited messaging channel: {channel}")

    if mode == IntegrationMode.MOCK.value:
        status = "mock_delivered"
        if getattr(settings, "DEBUG", False) or getattr(settings, "TESTING_MODE", False):
            TEST_OUTBOX.append(
                {
                    "company_id": str(company.id),
                    "channel": channel,
                    "to": recipient,
                    "subject": subject,
                    "body": body,
                    "metadata": redact_sensitive_payload(metadata or {}),
                }
            )
            if channel == "email":
                write_dev_mock_mailbox(
                    recipient,
                    subject,
                    {"company_id": str(company.id), "body": body, **(metadata or {})},
                )
    else:
        status = "queued"

    return MessageDispatchLog.objects.create(
        company=company,
        channel=channel,
        recipient_masked=masked,
        template_code=template_code,
        mode=mode,
        status=status,
        idempotency_key=key,
        error_message="",
    )
