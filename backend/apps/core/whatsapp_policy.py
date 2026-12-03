"""Inbound-first WhatsApp Business Cloud API policy helper.

Enforces the updated brief rule across all CRM modules: outbound WhatsApp messages are strictly
permitted ONLY after a candidate has sent an inbound WhatsApp message to the same company
(evidenced by an inbound WhatsApp ChatbotSession or verified WhatsAppWebhookEvent).
"""

from __future__ import annotations

from django.apps import apps
from django.core.exceptions import ValidationError as DjangoValidationError

from apps.core.crypto import normalize_indian_phone


def has_inbound_whatsapp_conversation(*, company, recipient_phone: str) -> bool:
    """Return True iff the recipient phone initiated an inbound WhatsApp thread with this tenant."""
    if company is None or not (recipient_phone or "").strip():
        return False

    raw = (recipient_phone or "").strip()
    candidates = {raw, raw.lstrip("+")}
    try:
        normalized = normalize_indian_phone(raw)
        candidates.add(normalized)
        candidates.add(normalized.lstrip("+"))
    except DjangoValidationError:
        normalized = raw

    ChatbotSession = apps.get_model("chatbot", "ChatbotSession")
    if ChatbotSession.objects.filter(
        company=company,
        channel="whatsapp",
        external_user_ref__in=candidates,
    ).exists():
        return True

    WhatsAppWebhookEvent = apps.get_model("chatbot", "WhatsAppWebhookEvent")
    return WhatsAppWebhookEvent.objects.filter(
        company=company,
        from_phone__in=candidates,
        signature_valid=True,
    ).exists()
