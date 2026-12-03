"""Phase 6 workflow parity, inbound-first WhatsApp, localization & provider tests."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.accounts.models import PortalType, User
from apps.accounts.tokens import issue_portal_tokens
from apps.chatbot.localization import TRANSLATIONS, get_localized_text
from apps.chatbot.models import ChatbotChannel, ChatbotSession
from apps.core.messaging import TEST_OUTBOX
from apps.interviews.jobs import send_interview_reminder
from apps.interviews.models import Interview, InterviewStatus
from apps.jobs.models import ApplicationStatus, Job
from apps.jobs.services import submit_application
from apps.offers.jobs import send_offer_notification
from apps.offers.models import OfferLetter, OfferStatus
from apps.tenants.models import AuditLog, Company
from tests.test_phase3_screening_candidates import _login_staff


@pytest.fixture
def parity_tenants(db) -> dict[str, Company]:
    call_command("seed_synthetic_data")
    return {
        "acme": Company.objects.get(slug="acme-staffing-synth"),
        "horizon": Company.objects.get(slug="horizon-tech-synth"),
    }


@pytest.mark.django_db
def test_inbound_first_whatsapp_across_domains_and_tenant_isolation(client, parity_tenants):
    TEST_OUTBOX.clear()
    acme = parity_tenants["acme"]
    horizon = parity_tenants["horizon"]

    recruiter_user = User.objects.get(company=acme, email="recruiter@acme.example.test")
    cand_user = User.objects.get(company=acme, email="candidate@acme.example.test")
    job = Job.objects.filter(company=acme, slug="senior-python-engineer-acme").first()
    assert job is not None

    cand_phone = cand_user.get_phone_decrypted() or "+919000000107"
    app = submit_application(
        job=job,
        full_name=cand_user.full_name,
        email=cand_user.email,
        phone=cand_phone,
        source_code="career_page",
        consent_accepted=True,
        require_open_job=True,
    )
    app.status = ApplicationStatus.OFFER_SENT
    app.save(update_fields=["status", "updated_at"])

    # 1. Cross-tenant isolation: inbound WhatsApp in Horizon must NOT unlock Acme outbound send
    ChatbotSession.objects.create(
        company=horizon,
        channel=ChatbotChannel.WHATSAPP,
        external_user_ref=cand_phone,
    )
    recruiter_tokens = _login_staff(client, "recruiter@acme.example.test")
    blocked = client.post(
        "/api/v1/messaging/whatsapp/send/",
        data=json.dumps({"recipient_phone": cand_phone, "language": "en", "body": "Hi from Acme"}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {recruiter_tokens['access']}",
    )
    assert blocked.status_code == 403
    assert AuditLog.objects.filter(
        company=acme, action="messaging.whatsapp_unsolicited_blocked"
    ).exists()

    # 2. Offer & Interview reminder jobs must send Email ONLY (never unsolicited WhatsApp)
    offer = OfferLetter.objects.create(
        company=acme,
        application=app,
        candidate=app.candidate,
        job=job,
        created_by=recruiter_user,
        status=OfferStatus.SENT,
        designation="Senior Backend Engineer",
        work_location="Bengaluru",
        joining_date=(timezone.now() + timedelta(days=30)).date(),
        annual_ctc_inr=2400000,
        terms_and_conditions="Standard employment terms.",
        sent_at=timezone.now() - timedelta(days=5),
        expires_at=timezone.now() + timedelta(days=2),
    )
    TEST_OUTBOX.clear()
    send_offer_notification(
        company_id=str(acme.id), offer_id=str(offer.id), event_type="offer_sent"
    )
    assert any(m["channel"] == "email" for m in TEST_OUTBOX)
    assert not any(m["channel"] == "whatsapp" for m in TEST_OUTBOX)

    iv = Interview.objects.create(
        company=acme,
        application=app,
        job=job,
        candidate=app.candidate,
        round_number=1,
        title="Round 1 Technical AI",
        status=InterviewStatus.SCHEDULED,
        scheduled_start_at=timezone.now() + timedelta(hours=3),
        meeting_link="https://meet.google.com/synth-parity",
    )
    TEST_OUTBOX.clear()
    send_interview_reminder(company_id=str(acme.id), interview_id=str(iv.id))
    assert any(m["channel"] == "email" for m in TEST_OUTBOX)
    assert not any(m["channel"] == "whatsapp" for m in TEST_OUTBOX)

    # 3. Once candidate initiates inbound WhatsApp with Acme, both reminders & staff replies work
    ChatbotSession.objects.create(
        company=acme,
        candidate=app.candidate,
        channel=ChatbotChannel.WHATSAPP,
        external_user_ref=cand_phone,
    )
    TEST_OUTBOX.clear()
    send_offer_notification(
        company_id=str(acme.id), offer_id=str(offer.id), event_type="offer_day5_reminder"
    )
    send_interview_reminder(company_id=str(acme.id), interview_id=str(iv.id))
    assert sum(1 for m in TEST_OUTBOX if m["channel"] == "whatsapp") == 2


@pytest.mark.django_db
def test_pr1_003_multilingual_status_prompt_directs_to_portal_login(client, parity_tenants):
    acme = parity_tenants["acme"]
    for lang in ("en", "ta", "hi"):
        assert "status_need_verify" in TRANSLATIONS[lang]
        text = get_localized_text(lang, "status_need_verify")
        assert "candidate portal" in text.lower()
        assert "passkey" in text.lower()
        assert "otp" not in text.lower()

        session_res = client.post(
            f"/api/v1/chatbot/{acme.slug}/sessions/",
            data=json.dumps({"language": lang}),
            content_type="application/json",
        )
        assert session_res.status_code == 201
        sid = session_res.json()["id"]
        status_res = client.post(
            f"/api/v1/chatbot/{acme.slug}/sessions/{sid}/messages/",
            data=json.dumps({"intent": "status_check", "text": "Status"}),
            content_type="application/json",
        )
        assert status_res.status_code == 200
        assert "candidate portal" in status_res.json()["reply"].lower()

    # Authenticated Candidate Portal user STILL gets their own status immediately
    cand_user = User.objects.get(company=acme, email="candidate@acme.example.test")
    tokens = issue_portal_tokens(cand_user, PortalType.CANDIDATE)
    auth_start = client.post(
        f"/api/v1/chatbot/{acme.slug}/sessions/",
        data=json.dumps({"language": "en"}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {tokens['access']}",
    )
    assert auth_start.json()["identity_verified"] is True
