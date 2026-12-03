"""Tenant-scoped offer notification, expiry & joining reminder runners (/jobs/offer-expiry)."""

from __future__ import annotations

import hashlib
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.core.messaging import dispatch_message
from apps.core.whatsapp_policy import has_inbound_whatsapp_conversation
from apps.offers.models import OfferLetter, OfferStatus, OnboardingRecord
from apps.tenants.models import Company, Notification
from apps.tenants.services import record_audit_event


def _bounded_key(prefix: str, raw: str) -> str:
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}:{digest}"[:120]


def send_offer_notification(
    *,
    company_id: str,
    offer_id: str,
    event_type: str = "offer_sent",
) -> dict:
    """Dispatch idempotent links-only email & optional WhatsApp notice for an OfferLetter."""
    company = Company.objects.get(id=company_id)
    offer = OfferLetter.objects.select_related("candidate", "job").get(id=offer_id)
    if offer.company_id != company.id:
        raise PermissionError("Cross-tenant offer notification denied.")

    portal_link = f"{getattr(settings, 'PORTAL_BASE_URL', 'http://localhost:5173')}/candidate/offers"
    subject_map = {
        "offer_sent": f"Portal Update: Offer Letter Ready — {company.name}",
        "offer_day5_reminder": f"Reminder: Review Your Offer in {company.name} Portal",
        "offer_expired": f"Offer Update: {offer.designation} — {company.name}",
    }
    body_map = {
        "offer_sent": (
            f"Dear {offer.candidate.full_name}, your approved offer for {offer.designation} "
            f"is ready. Sign in to the Candidate Portal with your passkey to review details "
            f"and respond: {portal_link}"
        ),
        "offer_day5_reminder": (
            f"Reminder: Your offer for {offer.designation} expires soon. "
            f"Sign in to the Candidate Portal with your passkey to accept or decline: {portal_link}"
        ),
        "offer_expired": (
            f"Offer validity window for {offer.designation} has elapsed. View status in portal: "
            f"{portal_link}"
        ),
    }

    log = dispatch_message(
        company=company,
        channel="email",
        recipient=offer.candidate.email,
        subject=subject_map.get(event_type, subject_map["offer_sent"]),
        body=body_map.get(event_type, body_map["offer_sent"]),
        template_code=event_type,
        idempotency_key=_bounded_key("offer-email", f"{company.id}:{offer.id}:{event_type}"),
        metadata={"offer_id": str(offer.id), "application_id": str(offer.application_id)},
    )
    dispatched = [str(log.id)]

    try:
        phone = offer.candidate.get_phone_decrypted()
    except RuntimeError:
        phone = ""
    if (
        phone
        and event_type in {"offer_sent", "offer_day5_reminder"}
        and has_inbound_whatsapp_conversation(company=company, recipient_phone=phone)
    ):
        wa_log = dispatch_message(
            company=company,
            channel="whatsapp",
            recipient=phone,
            subject=subject_map[event_type],
            body=body_map[event_type],
            template_code=event_type,
            idempotency_key=_bounded_key("offer-wa", f"{company.id}:{offer.id}:{event_type}"),
            metadata={"offer_id": str(offer.id)},
        )
        dispatched.append(str(wa_log.id))

    return {"dispatched_count": len(dispatched), "dispatch_ids": dispatched}


def process_offer_reminders_and_expiry(*, company_id: str | None = None) -> dict:
    """Send day-5 validity reminders and auto-expire overdue sent offers per tenant."""
    now = timezone.now()
    qs = OfferLetter.objects.filter(status=OfferStatus.SENT).select_related(
        "company", "candidate", "job"
    )
    if company_id:
        qs = qs.filter(company_id=company_id)

    reminded = 0
    expired = 0
    for offer in qs:
        if offer.expires_at and now > offer.expires_at:
            offer.status = OfferStatus.EXPIRED
            offer.save(update_fields=["status", "updated_at"])
            record_audit_event(
                company=offer.company,
                action="offer.expired",
                module="offers",
                target_type="OfferLetter",
                target_id=str(offer.id),
                reason="Offer validity period expired automatically.",
            )
            Notification.objects.create(
                company=offer.company,
                portal_scope="staff",
                title=f"Offer Expired: {offer.candidate.full_name}",
                message=f"Offer for {offer.designation} passed validity ({offer.validity_days}d).",
            )
            expired += 1
        elif offer.sent_at and offer.day5_reminder_sent_at is None:
            reminder_days = max(1, int(offer.validity_days) - 2)
            if now >= offer.sent_at + timedelta(days=reminder_days):
                send_offer_notification(
                    company_id=str(offer.company_id),
                    offer_id=str(offer.id),
                    event_type="offer_day5_reminder",
                )
                offer.day5_reminder_sent_at = now
                offer.save(update_fields=["day5_reminder_sent_at", "updated_at"])
                record_audit_event(
                    company=offer.company,
                    action="offer.day5_reminder_sent",
                    module="offers",
                    target_type="OfferLetter",
                    target_id=str(offer.id),
                )
                reminded += 1
    return {"reminded_count": reminded, "expired_count": expired}


def send_joining_reminders(*, company_id: str | None = None) -> dict:
    """Dispatch idempotent joining reminders with 24h cooldown for pg_cron polling."""
    now = timezone.now()
    horizon_date = (now + timedelta(days=3)).date()
    cooldown_cutoff = now - timedelta(hours=24)
    qs = OnboardingRecord.objects.filter(
        Q(last_reminder_at__isnull=True) | Q(last_reminder_at__lte=cooldown_cutoff),
        joining_status__in=[
            OnboardingRecord.JoiningStatus.PENDING,
            OnboardingRecord.JoiningStatus.REMINDER_SENT,
        ],
        expected_joining_date__lte=horizon_date,
    ).select_related("company", "candidate", "offer", "application")
    if company_id:
        qs = qs.filter(company_id=company_id)

    reminded = 0
    for rec in qs:
        dispatch_message(
            company=rec.company,
            channel="email",
            recipient=rec.candidate.email,
            subject=f"Joining Reminder: {rec.offer.designation} — {rec.company.name}",
            body=(
                f"Dear {rec.candidate.full_name}, your joining date is "
                f"{rec.expected_joining_date.isoformat()}. Please ensure all 7 onboarding "
                "documents are uploaded cleanly."
            ),
            template_code="joining_reminder",
            idempotency_key=_bounded_key(
                "join-rem", f"{rec.company_id}:{rec.id}:{rec.reminder_count}"
            ),
            metadata={"onboarding_id": str(rec.id)},
        )
        rec.joining_status = OnboardingRecord.JoiningStatus.REMINDER_SENT
        rec.reminder_count += 1
        rec.last_reminder_at = now
        rec.save(
            update_fields=["joining_status", "reminder_count", "last_reminder_at", "updated_at"]
        )
        record_audit_event(
            company=rec.company,
            action="onboarding.joining_reminder_sent",
            module="onboarding",
            target_type="OnboardingRecord",
            target_id=str(rec.id),
        )
        reminded += 1
    return {"reminded_count": reminded}
