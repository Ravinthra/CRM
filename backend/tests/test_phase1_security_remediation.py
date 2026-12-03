"""Phase 1 Security Audit Remediation regression tests (PR #1 + CRM audit findings)."""

from __future__ import annotations

import hashlib
import hmac
import json
from types import SimpleNamespace

import pytest
from django.db import IntegrityError
from django.test import RequestFactory

from apps.accounts.models import PortalType, User
from apps.accounts.tokens import issue_portal_tokens
from apps.assessments.judge0 import validate_judge0_endpoint
from apps.candidates.models import Candidate, TalentPoolEntry
from apps.core.messaging import TEST_OUTBOX, dispatch_message, redact_sensitive_payload
from apps.jobs.models import Application, Job, JobStatus
from apps.tenants.services import _client_ip, create_company_with_defaults


def _sign_wa(raw_body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


@pytest.fixture
def sec_tenants(db):
    comp_a, _ = create_company_with_defaults(name="SecAlpha Corp", slug="secalpha")
    comp_b, _ = create_company_with_defaults(name="SecBeta Corp", slug="secbeta")
    staff_a = User.objects.create_user(
        email="staff.a@secalpha.invalid",
        full_name="Staff A",
        company=comp_a,
        portal_type=PortalType.STAFF,
    )
    staff_b = User.objects.create_user(
        email="staff.b@secbeta.invalid",
        full_name="Staff B",
        company=comp_b,
        portal_type=PortalType.STAFF,
    )
    return comp_a, comp_b, staff_a, staff_b


@pytest.mark.django_db
@pytest.mark.parametrize(
    "bad_secret",
    [
        "",
        "   ",
        "dev-only-whatsapp-webhook-secret-change-me",
        "replace-with-meta-app-secret",
        "placeholder-secret",
    ],
)
def test_pr1_001_whatsapp_webhook_fails_closed_on_missing_or_placeholder_secret(
    client, settings, sec_tenants, bad_secret
):
    comp_a, _, _, _ = sec_tenants
    settings.WHATSAPP_APP_SECRET = bad_secret
    settings.WHATSAPP_VERIFY_TOKEN = bad_secret

    get_resp = client.get(
        f"/api/v1/webhooks/whatsapp/{comp_a.slug}/",
        {"hub.mode": "subscribe", "hub.verify_token": bad_secret, "hub.challenge": "12345"},
    )
    assert get_resp.status_code == 403

    payload = {"message_id": "wamid.failclosed.1", "from_phone": "+919876543210", "text": "Hi"}
    raw = json.dumps(payload).encode("utf-8")
    sig = _sign_wa(raw, bad_secret or "dummy")
    post_resp = client.post(
        f"/api/v1/webhooks/whatsapp/{comp_a.slug}/",
        data=raw,
        content_type="application/json",
        HTTP_X_HUB_SIGNATURE_256=sig,
    )
    assert post_resp.status_code == 403


@pytest.mark.django_db
def test_pr1_002_chatbot_requires_explicit_open_same_tenant_job_selection(client, sec_tenants):
    comp_a, comp_b, staff_a, staff_b = sec_tenants
    open_job_a = Job.objects.create(
        company=comp_a,
        title="Backend Engineer",
        slug="backend-eng",
        status=JobStatus.OPEN,
        created_by=staff_a,
    )
    closed_job_a = Job.objects.create(
        company=comp_a,
        title="Closed Role",
        slug="closed-role",
        status=JobStatus.CLOSED_FILLED,
        created_by=staff_a,
    )
    open_job_b = Job.objects.create(
        company=comp_b,
        title="Beta Role",
        slug="beta-role",
        status=JobStatus.OPEN,
        created_by=staff_b,
    )

    def _run_intake(company_slug: str, job_slug: str | None, email: str, phone: str):
        body = {"language": "en"}
        if job_slug is not None:
            body["job_slug"] = job_slug
        start = client.post(
            f"/api/v1/chatbot/{company_slug}/sessions/",
            data=json.dumps(body),
            content_type="application/json",
        )
        assert start.status_code == 201
        sid = start.json()["id"]
        client.post(
            f"/api/v1/chatbot/{company_slug}/sessions/{sid}/messages/",
            data=json.dumps({"intent": "start_intake"}),
            content_type="application/json",
        )
        client.post(
            f"/api/v1/chatbot/{company_slug}/sessions/{sid}/messages/",
            data=json.dumps(
                {
                    "identity_payload": {
                        "full_name": "Test Candidate",
                        "email": email,
                        "phone": phone,
                        "consent_accepted": True,
                    }
                }
            ),
            content_type="application/json",
        )
        for msg in [
            "B.Tech",
            "3 years",
            "Python Developer",
            "Python, Django",
            "CRM project",
            "12 LPA",
            "15 days",
            "Weekdays",
            "skip",
        ]:
            resp = client.post(
                f"/api/v1/chatbot/{company_slug}/sessions/{sid}/messages/",
                data=json.dumps({"text": msg}),
                content_type="application/json",
            )
            assert resp.status_code == 200
        return resp.json()

    # 1. No job selected -> saves Candidate + TalentPoolEntry, zero Application created
    no_job_res = _run_intake(comp_a.slug, None, "nojob@synth-crm.invalid", "+919800000001")
    assert no_job_res["session"]["application_id"] is None
    cand_no_job = Candidate.find_by_email(comp_a, "nojob@synth-crm.invalid")
    assert cand_no_job is not None
    assert cand_no_job.is_talent_pool is True
    assert TalentPoolEntry.objects.filter(company=comp_a, candidate=cand_no_job).exists()
    assert Application.objects.filter(company=comp_a, candidate=cand_no_job).count() == 0

    # 2. Closed job selected -> no Application created
    closed_res = _run_intake(
        comp_a.slug, closed_job_a.slug, "closed@synth-crm.invalid", "+919800000002"
    )
    assert closed_res["session"]["application_id"] is None

    # 3. Cross-tenant job_slug -> no Application created in either company
    cross_res = _run_intake(
        comp_a.slug, open_job_b.slug, "cross@synth-crm.invalid", "+919800000003"
    )
    assert cross_res["session"]["application_id"] is None
    assert Application.objects.filter(company=comp_b).count() == 0

    # 4. Valid open same-tenant job_slug -> creates Application
    valid_res = _run_intake(
        comp_a.slug, open_job_a.slug, "valid@synth-crm.invalid", "+919800000004"
    )
    assert valid_res["session"]["application_id"] is not None
    assert Application.objects.filter(company=comp_a, job=open_job_a).count() == 1


@pytest.mark.django_db
def test_pr1_003_chatbot_status_check_requires_authenticated_candidate_session(client, sec_tenants):
    comp_a, comp_b, staff_a, _ = sec_tenants
    job_a = Job.objects.create(
        company=comp_a,
        title="QA Engineer",
        slug="qa-eng",
        status=JobStatus.OPEN,
        created_by=staff_a,
    )
    cand_user_a = User.objects.create_user(
        email="cand.a@synth-crm.invalid",
        full_name="Cand A",
        company=comp_a,
        portal_type=PortalType.CANDIDATE,
        phone="+919800000010",
    )
    cand_user_b = User.objects.create_user(
        email="cand.b@synth-crm.invalid",
        full_name="Cand B",
        company=comp_b,
        portal_type=PortalType.CANDIDATE,
        phone="+919800000011",
    )
    cand_a = Candidate.objects.create(
        company=comp_a,
        portal_user=cand_user_a,
        full_name="Cand A",
        email="cand.a@synth-crm.invalid",
    )
    Application.objects.create(company=comp_a, job=job_a, candidate=cand_a)

    # Unauthenticated session submitting identity_payload must NOT verify identity or leak status
    anon_start = client.post(
        f"/api/v1/chatbot/{comp_a.slug}/sessions/",
        data=json.dumps({"job_slug": job_a.slug, "language": "en"}),
        content_type="application/json",
    )
    anon_sid = anon_start.json()["id"]
    client.post(
        f"/api/v1/chatbot/{comp_a.slug}/sessions/{anon_sid}/messages/",
        data=json.dumps({"intent": "start_intake"}),
        content_type="application/json",
    )
    id_resp = client.post(
        f"/api/v1/chatbot/{comp_a.slug}/sessions/{anon_sid}/messages/",
        data=json.dumps(
            {
                "identity_payload": {
                    "full_name": "Cand A",
                    "email": "cand.a@synth-crm.invalid",
                    "phone": "+919800000010",
                    "consent_accepted": True,
                }
            }
        ),
        content_type="application/json",
    )
    assert id_resp.json()["session"]["identity_verified"] is False
    assert "email" not in id_resp.json()["session"]["collected_data_json"]

    anon_status = client.post(
        f"/api/v1/chatbot/{comp_a.slug}/sessions/{anon_sid}/messages/",
        data=json.dumps({"text": "Check status", "intent": "status_check"}),
        content_type="application/json",
    )
    assert "QA Engineer" not in anon_status.json()["reply"]

    # Cross-tenant candidate token on Company A must NOT reveal Company A status
    tokens_b = issue_portal_tokens(cand_user_b, PortalType.CANDIDATE)
    cross_start = client.post(
        f"/api/v1/chatbot/{comp_a.slug}/sessions/",
        data=json.dumps({"language": "en"}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {tokens_b['access']}",
    )
    assert cross_start.json()["identity_verified"] is False

    # Authenticated own-company candidate token CAN check own status
    tokens_a = issue_portal_tokens(cand_user_a, PortalType.CANDIDATE)
    auth_start = client.post(
        f"/api/v1/chatbot/{comp_a.slug}/sessions/",
        data=json.dumps({"language": "en"}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {tokens_a['access']}",
    )
    assert auth_start.json()["identity_verified"] is True
    auth_sid = auth_start.json()["id"]
    auth_status = client.post(
        f"/api/v1/chatbot/{comp_a.slug}/sessions/{auth_sid}/messages/",
        data=json.dumps({"text": "Check status", "intent": "status_check"}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {tokens_a['access']}",
    )
    assert "QA Engineer" in auth_status.json()["reply"]


@pytest.mark.django_db
def test_pr1_004_candidate_email_encrypted_at_rest_and_tenant_isolated(sec_tenants):
    comp_a, comp_b, _, _ = sec_tenants
    raw_email = "Priya.Secret@synth-crm.invalid"
    cand = Candidate.objects.create(
        company=comp_a,
        full_name="Priya Secret",
        email=raw_email,
    )

    assert cand.email == raw_email.lower()
    assert cand.email_encrypted
    assert raw_email.lower() not in cand.email_encrypted
    assert cand.email_hmac
    assert cand.email_masked == "pr***@synth-crm.invalid"
    assert raw_email.lower() not in str(cand)

    # Tenant-scoped blind index lookup & isolation
    assert Candidate.find_by_email(comp_a, "  PRIYA.SECRET@synth-crm.invalid ") == cand
    assert Candidate.find_by_email(comp_b, raw_email) is None

    # Same email allowed in Company B, blocked as duplicate in Company A
    cand_b = Candidate.objects.create(company=comp_b, full_name="Priya B", email=raw_email)
    assert cand_b.email_hmac != cand.email_hmac

    with pytest.raises(IntegrityError):
        Candidate.objects.create(company=comp_a, full_name="Dup", email=raw_email)


@pytest.mark.django_db
def test_adjacent_audit_fixes_messaging_redaction_ssrf_and_proxy_ip(
    settings, monkeypatch, tmp_path, sec_tenants
):
    comp_a, _, _, _ = sec_tenants
    TEST_OUTBOX.clear()
    mailbox_file = tmp_path / "mock_mailbox.json"
    settings.DEBUG = True
    monkeypatch.setenv("MOCK_MAILBOX_FILE", str(mailbox_file))

    redacted = redact_sensitive_payload(
        {"otp": "123456", "token": "secret-tok", "nested": {"password": "pw"}}
    )
    assert redacted["otp"] == "[REDACTED]"
    assert redacted["token"] == "[REDACTED]"
    assert redacted["nested"]["password"] == "[REDACTED]"

    with pytest.raises(ValueError, match="Prohibited sensitive key"):
        dispatch_message(
            company=comp_a,
            channel="email",
            recipient="user@synth-crm.invalid",
            subject="Portal Update",
            body="Open portal link",
            metadata={"otp": "123456"},
        )
    with pytest.raises(ValueError, match="Prohibited sensitive key"):
        dispatch_message(
            company=comp_a,
            channel="email",
            recipient="user@synth-crm.invalid",
            subject="Setup",
            body="Open portal link",
            metadata={"nested": {"setup_code": "ABCD-1234"}},
        )
    with pytest.raises(ValueError, match="Prohibited OTP, setup code, or password"):
        dispatch_message(
            company=comp_a,
            channel="email",
            recipient="user@synth-crm.invalid",
            subject="Login",
            body="Your OTP is: 123456",
        )

    dispatch_message(
        company=comp_a,
        channel="email",
        recipient="user@synth-crm.invalid",
        subject="Portal Update",
        body="Sign in at https://portal.example.invalid/candidate to review status.",
        metadata={"token": "secret-tok", "nested": {"api_key": "k-123"}},
    )
    captured = TEST_OUTBOX[-1]["metadata"]
    assert captured["token"] == "[REDACTED]"
    assert captured["nested"]["api_key"] == "[REDACTED]"
    disk_records = json.loads(mailbox_file.read_text(encoding="utf-8"))
    assert disk_records[-1]["token"] == "[REDACTED]"
    assert disk_records[-1]["nested"]["api_key"] == "[REDACTED]"

    # Judge0 SSRF checks
    with pytest.raises(ValueError):
        validate_judge0_endpoint("http://metadata.azure.internal/metadata/instance")
    with pytest.raises(ValueError):
        validate_judge0_endpoint("http://0.0.0.0:2358")

    # Trusted proxy IP parsing
    rf = RequestFactory()
    settings.TRUSTED_PROXY_IPS = ["10.0.0.1"]
    untrusted_req = rf.get("/", REMOTE_ADDR="203.0.113.5", HTTP_X_FORWARDED_FOR="1.2.3.4")
    assert _client_ip(untrusted_req) == "203.0.113.5"

    trusted_req = rf.get(
        "/",
        REMOTE_ADDR="10.0.0.1",
        HTTP_X_FORWARDED_FOR="9.9.9.9, 198.51.100.42, 10.0.0.1",
    )
    assert _client_ip(trusted_req) == "198.51.100.42"
    assert isinstance(SimpleNamespace(), object)
