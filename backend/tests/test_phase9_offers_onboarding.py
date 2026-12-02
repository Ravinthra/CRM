"""Phase 9 M7 Offers, WeasyPrint/Fallback PDF, Passkey Acceptance & 7-Doc Onboarding tests."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone

from apps.accounts.models import User
from apps.candidates.models import ScreeningOutcome, ScreeningResult
from apps.core.messaging import TEST_OUTBOX
from apps.jobs.models import ApplicationStatus, Job, JobStatus
from apps.jobs.services import submit_application
from apps.offers.models import (
    ONBOARDING_DOC_ORDER,
    OfferLetter,
    OfferStatus,
    OnboardingDocStatus,
    OnboardingDocument,
    OnboardingRecord,
)
from apps.offers.tasks import (
    process_offer_reminders_and_expiry_task,
    send_offer_notification_task,
)
from apps.tenants.models import AuditLog, Company
from tests.webauthn_test_helpers import SoftwareWebAuthnAuthenticator


def _auth_headers(token: str) -> dict[str, str]:
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _login_staff(client, email: str, password: str) -> dict:
    resp = client.post(
        "/api/v1/auth/staff/login/",
        data=json.dumps({"email": email, "password": password}),
        content_type="application/json",
    )
    assert resp.status_code == 200, resp.content
    return resp.json()


def _login_candidate_otp(client, company_slug: str, email: str) -> dict:
    pw = "SynthDemo@2026!"
    reg = client.post(
        "/api/v1/auth/candidate/register/",
        data=json.dumps(
            {
                "company_slug": company_slug,
                "email": email,
                "full_name": email.split("@")[0].replace(".", " ").title(),
                "phone": "+919000012345",
                "password": pw,
                "consent_accepted": True,
            }
        ),
        content_type="application/json",
    )
    if reg.status_code == 201:
        return reg.json()
    ver = client.post(
        "/api/v1/auth/candidate/login/",
        data=json.dumps(
            {
                "company_slug": company_slug,
                "email": email,
                "password": pw,
                "consent_accepted": True,
            }
        ),
        content_type="application/json",
    )
    assert ver.status_code == 200, ver.content
    return ver.json()


def _login_client_otp(client, company_slug: str, email: str) -> dict:
    ver = client.post(
        "/api/v1/auth/client/login/",
        data=json.dumps(
            {"company_slug": company_slug, "email": email, "password": "SynthDemo@2026!"}
        ),
        content_type="application/json",
    )
    assert ver.status_code == 200, ver.content
    return ver.json()


def _register_and_sign_offer_passkey(
    client,
    headers_cand: dict,
    offer_id: str,
    device_label: str = "MacBook Touch ID",
) -> tuple[str, dict]:
    auth_dev = SoftwareWebAuthnAuthenticator()
    reg_opts = client.post("/api/v1/auth/passkey/register/options/", **headers_cand)
    assert reg_opts.status_code == 200, reg_opts.content
    reg_cred = auth_dev.create_registration_credential(reg_opts.json()["options"])
    reg_ver = client.post(
        "/api/v1/auth/passkey/register/verify/",
        data=json.dumps(
            {
                "challenge_id": reg_opts.json()["challenge_id"],
                "credential": reg_cred,
                "device_label": device_label,
            }
        ),
        content_type="application/json",
        **headers_cand,
    )
    assert reg_ver.status_code == 201, reg_ver.content

    chal = client.post(f"/api/v1/candidate/offers/{offer_id}/passkey/options/", **headers_cand)
    assert chal.status_code == 200, chal.content
    assertion = auth_dev.create_assertion_credential(chal.json()["options"])
    return chal.json()["challenge_id"], assertion


@pytest.fixture
def phase9_tenants(db):
    call_command("seed_synthetic_data")
    return {
        "company_a": Company.objects.get(slug="acme-staffing-synth"),
        "company_b": Company.objects.get(slug="horizon-tech-synth"),
        "password": "SynthDemo@2026!",
    }


def _seed_selected_application(
    *,
    company: Company,
    job: Job,
    email: str,
    name: str,
    phone: str,
    match_score: float = 88.0,
    make_selected: bool = True,
):
    app = submit_application(
        job=job,
        full_name=name,
        email=email,
        phone=phone,
        consent_accepted=True,
    )
    ScreeningResult.objects.create(
        company=company,
        job=job,
        application=app,
        candidate=app.candidate,
        model_version="mock-gpt4o-mini-2026-v1",
        match_score=match_score,
        matched_skills_json=["Python", "Django", "MySQL 8"],
        missing_skills_json=[],
        experience_gap_years=0.0,
        evidence_lines_json=[{"skill": "Django", "line": "5 years backend APIs"}],
        reason_summary=f"Ranked at {match_score}% match score.",
        recommended_outcome=ScreeningOutcome.SHORTLISTED,
        final_outcome=ScreeningOutcome.SHORTLISTED,
    )
    if make_selected:
        app.status = ApplicationStatus.SELECTED
        app.save(update_fields=["status", "updated_at"])
    return app


@pytest.mark.django_db
def test_offer_template_draft_ctc_encryption_rbac_approval_and_pdf_download(
    client, phase9_tenants
) -> None:
    company_a = phase9_tenants["company_a"]
    pw = phase9_tenants["password"]

    recruiter = _login_staff(client, "recruiter@acme.example.test", pw)
    hr_mgr = _login_staff(client, "hrmanager@acme.example.test", pw)
    management = _login_staff(client, "management@acme.example.test", pw)
    interviewer = _login_staff(client, "interviewer@acme.example.test", pw)

    h_rec = _auth_headers(recruiter["access"])
    h_hr = _auth_headers(hr_mgr["access"])
    h_mgmt = _auth_headers(management["access"])
    h_int = _auth_headers(interviewer["access"])

    job = Job.objects.filter(company=company_a, status=JobStatus.OPEN).first()
    assert job is not None
    app = _seed_selected_application(
        company=company_a,
        job=job,
        email="offer.alpha@example.test",
        name="Kavya Offer Synth",
        phone="+919000009101",
    )

    # Seeded default template is present + Recruiter can create custom template
    list_tpl = client.get("/api/v1/offers/templates/", **h_rec)
    assert list_tpl.status_code == 200
    assert len(list_tpl.json()) >= 1

    new_tpl = client.post(
        "/api/v1/offers/templates/",
        data=json.dumps(
            {
                "name": "Senior Engineer Executive Offer",
                "designation": "Senior Python Engineer",
                "html_body": "<p>Offer for {{candidate_name}} — {{designation}} at {{annual_ctc_inr}}</p>",  # noqa: E501
                "terms_and_conditions": "1. Probation 6 months.\n2. Notice period 60 days.",
                "default_probation_months": 6,
            }
        ),
        content_type="application/json",
        **h_rec,
    )
    assert new_tpl.status_code == 201, new_tpl.content
    tpl_id = new_tpl.json()["id"]

    # Invalid CTC breakup sum must fail 400
    bad_breakup = client.post(
        "/api/v1/offers/",
        data=json.dumps(
            {
                "application_id": str(app.id),
                "template_id": tpl_id,
                "designation": "Senior Python Engineer",
                "work_location": "Bengaluru (Hybrid)",
                "joining_date": (date.today() + timedelta(days=21)).isoformat(),
                "annual_ctc_inr": 2400000,
                "ctc_breakup": {"basic_salary_inr": 900000, "hra_inr": 100000},
                "probation_months": 6,
            }
        ),
        content_type="application/json",
        **h_rec,
    )
    assert bad_breakup.status_code == 400

    # Valid offer draft with encrypted INR CTC breakup
    create_resp = client.post(
        "/api/v1/offers/",
        data=json.dumps(
            {
                "application_id": str(app.id),
                "template_id": tpl_id,
                "designation": "Senior Python Engineer",
                "work_location": "Bengaluru (Hybrid)",
                "joining_date": (date.today() + timedelta(days=21)).isoformat(),
                "annual_ctc_inr": 2400000,
                "ctc_breakup": {
                    "basic_salary_inr": 1080000,
                    "hra_inr": 540000,
                    "employer_pf_inr": 144000,
                    "performance_bonus_inr": 240000,
                    "special_allowance_inr": 396000,
                },
                "probation_months": 6,
            }
        ),
        content_type="application/json",
        **h_rec,
    )
    assert create_resp.status_code == 201, create_resp.content
    offer_data = create_resp.json()
    offer_id = offer_data["id"]
    assert offer_data["status"] == OfferStatus.DRAFT
    assert offer_data["validity_days"] == 7
    assert offer_data["ctc_breakup"]["basic_salary_inr"] == 1080000

    offer_obj = OfferLetter.objects.get(id=offer_id)
    assert offer_obj.ctc_breakup_encrypted != ""
    assert "1080000" not in offer_obj.ctc_breakup_encrypted

    # Cannot send offer before HR Manager approval (HR gets 400, Recruiter/Mgmt/Int get 403)
    assert client.post(f"/api/v1/offers/{offer_id}/send/", **h_hr).status_code == 400
    assert client.post(f"/api/v1/offers/{offer_id}/approve/", **h_rec).status_code == 403
    assert client.post(f"/api/v1/offers/{offer_id}/approve/", **h_mgmt).status_code == 403
    assert client.post(f"/api/v1/offers/{offer_id}/approve/", **h_int).status_code == 403
    assert (
        client.post(
            "/api/v1/offers/",
            data=json.dumps(
                {
                    "application_id": str(app.id),
                    "designation": "Blocked",
                    "work_location": "Chennai",
                    "joining_date": (date.today() + timedelta(days=10)).isoformat(),
                    "annual_ctc_inr": 1200000,
                }
            ),
            content_type="application/json",
            **h_mgmt,
        ).status_code
        == 403
    )

    # Recruiter lacks offers.update (403); HR Manager edits draft cleanly before approval
    blocked_patch = client.patch(
        f"/api/v1/offers/{offer_id}/",
        data=json.dumps({"work_location": "Chennai / Remote"}),
        content_type="application/json",
        **h_rec,
    )
    assert blocked_patch.status_code == 403

    patch_resp = client.patch(
        f"/api/v1/offers/{offer_id}/",
        data=json.dumps({"work_location": "Chennai / Remote"}),
        content_type="application/json",
        **h_hr,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["work_location"] == "Chennai / Remote"

    submit_resp = client.post(f"/api/v1/offers/{offer_id}/submit/", **h_rec)
    assert submit_resp.status_code == 200
    assert submit_resp.json()["status"] == OfferStatus.PENDING_APPROVAL

    # HR Manager approves & sends (generates PDF in storage)
    TEST_OUTBOX.clear()
    approve_resp = client.post(
        f"/api/v1/offers/{offer_id}/approve/",
        data=json.dumps({"send_immediately": True}),
        content_type="application/json",
        **h_hr,
    )
    assert approve_resp.status_code == 200, approve_resp.content
    approved = approve_resp.json()
    assert approved["status"] == OfferStatus.SENT
    assert approved["has_pdf"] is True
    assert approved["expires_at"] is not None

    app.refresh_from_db()
    assert app.status == ApplicationStatus.OFFER_SENT

    # Editing approved/sent offer must fail
    assert (
        client.patch(
            f"/api/v1/offers/{offer_id}/",
            data=json.dumps({"work_location": "Mumbai"}),
            content_type="application/json",
            **h_hr,
        ).status_code
        == 400
    )

    # Signed PDF download link + download + AuditLog
    link_resp = client.get(f"/api/v1/offers/{offer_id}/pdf/?issue_link=true", **h_rec)
    assert link_resp.status_code == 200
    dl_url = link_resp.json()["download_url"]
    assert dl_url.startswith(f"/api/v1/offers/{offer_id}/pdf/?token=")

    pdf_resp = client.get(dl_url, **h_rec)
    assert pdf_resp.status_code == 200
    assert pdf_resp["Content-Type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

    assert AuditLog.objects.filter(
        company=company_a, action="offer.pdf_downloaded", target_id=offer_id
    ).exists()


@pytest.mark.django_db
def test_offer_day5_reminder_and_day7_expiry_celery(client, phase9_tenants) -> None:
    company_a = phase9_tenants["company_a"]
    pw = phase9_tenants["password"]
    hr_mgr = _login_staff(client, "hrmanager@acme.example.test", pw)
    h_hr = _auth_headers(hr_mgr["access"])

    job = Job.objects.filter(company=company_a, status=JobStatus.OPEN).first()
    app = _seed_selected_application(
        company=company_a,
        job=job,
        email="offer.expiry@example.test",
        name="Tarun Expiry Synth",
        phone="+919000009102",
    )

    create_resp = client.post(
        "/api/v1/offers/",
        data=json.dumps(
            {
                "application_id": str(app.id),
                "designation": "Backend Engineer",
                "work_location": "Pune",
                "joining_date": (date.today() + timedelta(days=30)).isoformat(),
                "annual_ctc_inr": 1800000,
                "validity_days": 7,
            }
        ),
        content_type="application/json",
        **h_hr,
    )
    offer_id = create_resp.json()["id"]
    client.post(
        f"/api/v1/offers/{offer_id}/approve/",
        data=json.dumps({"send_immediately": True}),
        content_type="application/json",
        **h_hr,
    )

    # Backdate sent_at by 5d + 1h -> Day 5 reminder sent once
    offer = OfferLetter.objects.get(id=offer_id)
    now = timezone.now()
    offer.sent_at = now - timedelta(days=5, hours=1)
    offer.expires_at = now + timedelta(days=2)
    offer.save(update_fields=["sent_at", "expires_at", "updated_at"])

    TEST_OUTBOX.clear()
    sweep1 = process_offer_reminders_and_expiry_task(company_id=str(company_a.id))
    assert sweep1["reminded_count"] == 1
    assert sweep1["expired_count"] == 0
    offer.refresh_from_db()
    assert offer.day5_reminder_sent_at is not None

    # Repeat immediately -> idempotent, zero duplicate reminder
    sweep2 = process_offer_reminders_and_expiry_task(company_id=str(company_a.id))
    assert sweep2["reminded_count"] == 0

    # Backdate expires_at past 7-day window -> auto-expires
    offer.expires_at = now - timedelta(hours=2)
    offer.save(update_fields=["expires_at", "updated_at"])
    sweep3 = process_offer_reminders_and_expiry_task(company_id=str(company_a.id))
    assert sweep3["expired_count"] == 1
    offer.refresh_from_db()
    assert offer.status == OfferStatus.EXPIRED

    # Expired offer cannot issue passkey challenge for acceptance
    cand_auth = _login_candidate_otp(client, company_a.slug, "offer.expiry@example.test")
    h_cand = _auth_headers(cand_auth["access"])
    pk_req = client.post(
        f"/api/v1/candidate/offers/{offer_id}/passkey/options/",
        **h_cand,
    )
    assert pk_req.status_code == 400


@pytest.mark.django_db
def test_candidate_otp_acceptance_ip_audit_and_7_doc_onboarding(
    client, settings, phase9_tenants
) -> None:
    settings.TRUSTED_PROXY_IPS = ["127.0.0.1"]
    company_a = phase9_tenants["company_a"]
    pw = phase9_tenants["password"]
    hr_mgr = _login_staff(client, "hrmanager@acme.example.test", pw)
    recruiter = _login_staff(client, "recruiter@acme.example.test", pw)
    admin_auth = _login_staff(client, "admin@acme.example.test", pw)

    h_hr = _auth_headers(hr_mgr["access"])
    h_rec = _auth_headers(recruiter["access"])
    h_admin = _auth_headers(admin_auth["access"])

    job = Job.objects.filter(company=company_a, status=JobStatus.OPEN).first()
    cand_email = "offer.accept@example.test"
    app = _seed_selected_application(
        company=company_a,
        job=job,
        email=cand_email,
        name="Neha Accept Synth",
        phone="+919000009103",
    )

    create_resp = client.post(
        "/api/v1/offers/",
        data=json.dumps(
            {
                "application_id": str(app.id),
                "designation": "Staff Platform Engineer",
                "work_location": "Hyderabad",
                "joining_date": (date.today() + timedelta(days=2)).isoformat(),
                "annual_ctc_inr": 3000000,
            }
        ),
        content_type="application/json",
        **h_hr,
    )
    offer_id = create_resp.json()["id"]
    client.post(
        f"/api/v1/offers/{offer_id}/approve/",
        data=json.dumps({"send_immediately": True}),
        content_type="application/json",
        **h_hr,
    )

    cand_auth = _login_candidate_otp(client, company_a.slug, cand_email)
    h_cand = _auth_headers(cand_auth["access"])

    # Candidate lists own offer & downloads PDF
    c_offers = client.get("/api/v1/candidate/offers/", **h_cand)
    assert c_offers.status_code == 200
    assert len(c_offers.json()) == 1
    assert c_offers.json()[0]["annual_ctc_inr"] == 3000000

    c_pdf = client.get(f"/api/v1/candidate/offers/{offer_id}/pdf/", **h_cand)
    assert c_pdf.status_code == 200
    assert c_pdf.content.startswith(b"%PDF-")

    # Legacy OTP endpoint removed (404); outbound emails contain links only, zero OTPs
    assert (
        client.post(f"/api/v1/candidate/offers/{offer_id}/otp/request/", **h_cand).status_code
        == 404
    )
    for out_msg in TEST_OUTBOX:
        assert "otp" not in (out_msg.get("body") or "").lower()
        assert "otp" not in (out_msg.get("metadata") or {})

    # Accepting without passkey assertion fails 400
    bad_accept = client.post(
        f"/api/v1/candidate/offers/{offer_id}/respond/",
        data=json.dumps({"action": "accept"}),
        content_type="application/json",
        **h_cand,
    )
    assert bad_accept.status_code == 400

    # Register passkey and confirm offer acceptance -> captures IP, device, timestamp + 7 docs
    chal_id, assertion = _register_and_sign_offer_passkey(
        client, h_cand, offer_id, device_label="Candidate Pixel Fingerprint"
    )
    accept_resp = client.post(
        f"/api/v1/candidate/offers/{offer_id}/respond/",
        data=json.dumps(
            {
                "action": "accept",
                "challenge_id": chal_id,
                "credential": assertion,
            }
        ),
        content_type="application/json",
        HTTP_X_FORWARDED_FOR="203.0.113.42",
        HTTP_USER_AGENT="Mozilla/5.0 Phase9PasskeyTest",
        **h_cand,
    )
    assert accept_resp.status_code == 200, accept_resp.content
    assert accept_resp.json()["offer"]["status"] == OfferStatus.ACCEPTED

    offer = OfferLetter.objects.get(id=offer_id)
    assert offer.accepted_ip == "203.0.113.42"
    assert offer.accepted_at is not None
    assert "Candidate Pixel Fingerprint" in offer.accepted_device
    assert offer.accepted_passkey_id is not None

    app.refresh_from_db()
    assert app.status == ApplicationStatus.OFFER_ACCEPTED

    # Passkey challenge replay must fail
    replay = client.post(
        f"/api/v1/candidate/offers/{offer_id}/respond/",
        data=json.dumps(
            {
                "action": "accept",
                "challenge_id": chal_id,
                "credential": assertion,
            }
        ),
        content_type="application/json",
        **h_cand,
    )
    assert replay.status_code == 400

    # Verify all 7 mandatory onboarding document checklist items exist
    docs = list(OnboardingDocument.objects.filter(offer_id=offer_id))
    assert len(docs) == 7
    assert {d.doc_type for d in docs} == set(ONBOARDING_DOC_ORDER)
    doc_by_type = {d.doc_type: d for d in docs}

    # Candidate tries disallowed .exe upload -> rejected 400
    bad_file = SimpleUploadedFile("trojan.exe", b"MZ\x90\x00fake", content_type="application/octet-stream")  # noqa: E501
    bad_up = client.post(
        f"/api/v1/candidate/onboarding/documents/{doc_by_type['id_proof'].id}/upload/",
        data={"file": bad_file},
        **h_cand,
    )
    assert bad_up.status_code == 400

    # Upload valid PDF to id_proof and PNG + sensitive account ref to bank_details
    pdf_doc = SimpleUploadedFile("gov-id.pdf", b"%PDF-1.4\n%synth-id\n", content_type="application/pdf")  # noqa: E501
    up_id = client.post(
        f"/api/v1/candidate/onboarding/documents/{doc_by_type['id_proof'].id}/upload/",
        data={"file": pdf_doc, "sensitive_reference": "ABCDE1234F"},
        **h_cand,
    )
    assert up_id.status_code == 200, up_id.content
    assert up_id.json()["status"] == OnboardingDocStatus.UPLOADED
    assert up_id.json()["masked_reference"].endswith("234F")

    png_doc = SimpleUploadedFile(
        "cancelled-cheque.png",
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR",
        content_type="image/png",
    )
    up_bank = client.post(
        f"/api/v1/candidate/onboarding/documents/{doc_by_type['bank_details'].id}/upload/",
        data={"file": png_doc, "sensitive_reference": "HDFC000123456789"},
        **h_cand,
    )
    assert up_bank.status_code == 200
    bank_obj = OnboardingDocument.objects.get(id=doc_by_type["bank_details"].id)
    assert "6789" in bank_obj.masked_reference
    assert "HDFC000123456789" not in bank_obj.masked_reference
    assert "HDFC000123456789" not in bank_obj.sensitive_metadata_encrypted

    # Recruiter can view queue but cannot verify/reject (403)
    assert client.get("/api/v1/onboarding/", **h_rec).status_code == 200
    assert (
        client.post(
            f"/api/v1/onboarding/documents/{doc_by_type['id_proof'].id}/review/",
            data=json.dumps({"decision": "verified"}),
            content_type="application/json",
            **h_rec,
        ).status_code
        == 403
    )

    # HR rejecting doc WITHOUT written reason fails 400
    no_reason_reject = client.post(
        f"/api/v1/onboarding/documents/{doc_by_type['id_proof'].id}/review/",
        data=json.dumps({"decision": "rejected", "reason": ""}),
        content_type="application/json",
        **h_hr,
    )
    assert no_reason_reject.status_code == 400

    # HR rejects id_proof WITH reason + verifies bank_details
    reject_resp = client.post(
        f"/api/v1/onboarding/documents/{doc_by_type['id_proof'].id}/review/",
        data=json.dumps(
            {"decision": "rejected", "reason": "Left edge cropped; upload full Aadhaar/PAN PDF."}
        ),
        content_type="application/json",
        **h_hr,
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["status"] == OnboardingDocStatus.REJECTED

    verify_bank = client.post(
        f"/api/v1/onboarding/documents/{doc_by_type['bank_details'].id}/review/",
        data=json.dumps({"decision": "verified", "reason": "Cheque & IFSC verified."}),
        content_type="application/json",
        **h_hr,
    )
    assert verify_bank.status_code == 200
    assert verify_bank.json()["status"] == OnboardingDocStatus.VERIFIED

    # Candidate re-uploads rejected id_proof (reupload_count == 1)
    pdf_reupload = SimpleUploadedFile(
        "gov-id-clear.pdf", b"%PDF-1.4\n%clear-synth-id\n", content_type="application/pdf"
    )
    reupload_resp = client.post(
        f"/api/v1/candidate/onboarding/documents/{doc_by_type['id_proof'].id}/upload/",
        data={"file": pdf_reupload, "sensitive_reference": "ABCDE1234F"},
        **h_cand,
    )
    assert reupload_resp.status_code == 200
    assert reupload_resp.json()["reupload_count"] == 1
    assert reupload_resp.json()["status"] == OnboardingDocStatus.UPLOADED

    # Staff downloads uploaded doc via signed URL + verifies
    dl_link = client.get(
        f"/api/v1/onboarding/documents/{doc_by_type['id_proof'].id}/download/?issue_link=true",
        **h_hr,
    )
    assert dl_link.status_code == 200
    doc_bytes = client.get(dl_link.json()["download_url"], **h_hr)
    assert doc_bytes.status_code == 200
    assert doc_bytes.content.startswith(b"%PDF-1.4")

    verify_id = client.post(
        f"/api/v1/onboarding/documents/{doc_by_type['id_proof'].id}/review/",
        data=json.dumps({"decision": "verified", "reason": "Re-uploaded ID is clear."}),
        content_type="application/json",
        **h_hr,
    )
    assert verify_id.status_code == 200

    # Joining reminders Celery endpoint + HR Manager confirm Joined (Admin & Recruiter blocked 403)
    rem_resp = client.post("/api/v1/onboarding/send-reminders/", **h_hr)
    assert rem_resp.status_code == 200
    assert rem_resp.json()["reminded_count"] >= 1

    rec = OnboardingRecord.objects.get(offer_id=offer_id)
    assert (
        client.post(
            f"/api/v1/onboarding/{rec.id}/joining/",
            data=json.dumps({"joining_status": "joined"}),
            content_type="application/json",
            **h_admin,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/onboarding/{rec.id}/joining/",
            data=json.dumps({"joining_status": "joined"}),
            content_type="application/json",
            **h_rec,
        ).status_code
        == 403
    )

    joined_resp = client.post(
        f"/api/v1/onboarding/{rec.id}/joining/",
        data=json.dumps({"joining_status": "joined", "notes": "Reported Day 1 at Bengaluru HQ."}),
        content_type="application/json",
        **h_hr,
    )
    assert joined_resp.status_code == 200, joined_resp.content
    assert joined_resp.json()["onboarding"]["joining_status"] == "joined"

    app.refresh_from_db()
    assert app.status == ApplicationStatus.JOINED

    # Timeline includes Offer & Onboarding events
    timeline_resp = client.get(f"/api/v1/candidates/{app.candidate_id}/timeline/", **h_rec)
    assert timeline_resp.status_code == 200
    event_types = {e["event_type"] for e in timeline_resp.json()["events"]}
    assert {
        "offer_created",
        "offer_approved",
        "offer_sent",
        "offer_accepted",
        "onboarding_doc_uploaded",
        "onboarding_doc_verified",
        "joining_joined",
    }.issubset(event_types)


@pytest.mark.django_db
def test_decline_not_joined_next_candidate_client_portal_and_tenant_isolation(
    client, phase9_tenants
) -> None:
    company_a = phase9_tenants["company_a"]
    company_b = phase9_tenants["company_b"]
    pw = phase9_tenants["password"]

    hr_a = _login_staff(client, "hrmanager@acme.example.test", pw)
    admin_b = _login_staff(client, "admin@horizon.example.test", pw)
    client_a = _login_client_otp(client, company_a.slug, "client@acme.example.test")

    h_hr_a = _auth_headers(hr_a["access"])
    h_admin_b = _auth_headers(admin_b["access"])
    h_client_a = _auth_headers(client_a["access"])

    # Agency job in Company A with 3 scored candidates
    agency_job = Job.objects.create(
        company=company_a,
        created_by=User.objects.filter(
            company=company_a, email="hrmanager@acme.example.test"
        ).first(),
        title="Agency Lead Architect (Synth)",
        slug="agency-lead-architect-synth",
        description="Agency lead engineering requisition for synthetic offer/decline tests.",
        department="Engineering",
        location="Bengaluru",
        is_agency_job=True,
        salary_min_inr=2000000,
        salary_max_inr=3600000,
        status=JobStatus.OPEN,
    )

    app1 = _seed_selected_application(
        company=company_a,
        job=agency_job,
        email="decline.cand1@example.test",
        name="Decline Candidate 1 Synth",
        phone="+919000009111",
        match_score=91.0,
    )
    app2 = _seed_selected_application(
        company=company_a,
        job=agency_job,
        email="notjoined.cand2@example.test",
        name="Backup Candidate 2 Synth",
        phone="+919000009112",
        match_score=86.0,
    )
    _seed_selected_application(
        company=company_a,
        job=agency_job,
        email="bench.cand3@example.test",
        name="Bench Candidate 3 Synth",
        phone="+919000009113",
        match_score=79.0,
        make_selected=False,
    )

    # Offer 1 sent -> Candidate 1 declines via OTP requiring written reason
    off1_id = client.post(
        "/api/v1/offers/",
        data=json.dumps(
            {
                "application_id": str(app1.id),
                "designation": "Lead Architect",
                "work_location": "Bengaluru",
                "joining_date": (date.today() + timedelta(days=14)).isoformat(),
                "annual_ctc_inr": 3200000,
            }
        ),
        content_type="application/json",
        **h_hr_a,
    ).json()["id"]
    client.post(
        f"/api/v1/offers/{off1_id}/approve/",
        data=json.dumps({"send_immediately": True}),
        content_type="application/json",
        **h_hr_a,
    )

    c1_auth = _login_candidate_otp(client, company_a.slug, "decline.cand1@example.test")
    h_c1 = _auth_headers(c1_auth["access"])

    # Missing decline reason fails 400
    assert (
        client.post(
            f"/api/v1/candidate/offers/{off1_id}/respond/",
            data=json.dumps({"action": "decline", "decline_reason": ""}),
            content_type="application/json",
            **h_c1,
        ).status_code
        == 400
    )
    dec_resp = client.post(
        f"/api/v1/candidate/offers/{off1_id}/respond/",
        data=json.dumps(
            {
                "action": "decline",
                "decline_reason": "Accepted competing remote leadership offer.",
            }
        ),
        content_type="application/json",
        **h_c1,
    )
    assert dec_resp.status_code == 200
    assert dec_resp.json()["offer"]["status"] == OfferStatus.DECLINED
    assert dec_resp.json()["next_candidates_count"] >= 2

    app1.refresh_from_db()
    assert app1.status == ApplicationStatus.OFFER_DECLINED

    # Next-best candidate suggestion ranks Backup Candidate 2 first
    next_resp = client.get(f"/api/v1/offers/next-candidates/{agency_job.id}/", **h_hr_a)
    assert next_resp.status_code == 200
    assert next_resp.json()["suggestions"][0]["candidate_id"] == str(app2.candidate_id)

    # Offer 2 accepted then marked Not Joined -> status NO_SHOW & recommends Candidate 3
    off2_id = client.post(
        "/api/v1/offers/",
        data=json.dumps(
            {
                "application_id": str(app2.id),
                "designation": "Lead Architect",
                "work_location": "Bengaluru",
                "joining_date": (date.today() + timedelta(days=10)).isoformat(),
                "annual_ctc_inr": 2900000,
            }
        ),
        content_type="application/json",
        **h_hr_a,
    ).json()["id"]
    client.post(
        f"/api/v1/offers/{off2_id}/approve/",
        data=json.dumps({"send_immediately": True}),
        content_type="application/json",
        **h_hr_a,
    )
    c2_auth = _login_candidate_otp(client, company_a.slug, "notjoined.cand2@example.test")
    h_c2 = _auth_headers(c2_auth["access"])
    chal2_id, assert2 = _register_and_sign_offer_passkey(
        client, h_c2, off2_id, device_label="Candidate2 Laptop"
    )
    acc2 = client.post(
        f"/api/v1/candidate/offers/{off2_id}/respond/",
        data=json.dumps({"action": "accept", "challenge_id": chal2_id, "credential": assert2}),
        content_type="application/json",
        **h_c2,
    )
    assert acc2.status_code == 200, acc2.content

    rec2 = OnboardingRecord.objects.get(offer_id=off2_id)
    not_joined = client.post(
        f"/api/v1/onboarding/{rec2.id}/joining/",
        data=json.dumps({"joining_status": "not_joined", "notes": "No-show on Day 1."}),
        content_type="application/json",
        **h_hr_a,
    )
    assert not_joined.status_code == 200
    assert not_joined.json()["onboarding"]["joining_status"] == "not_joined"
    assert not_joined.json()["onboarding"]["next_best_candidate_id"] is not None
    app2.refresh_from_db()
    assert app2.status == ApplicationStatus.NO_SHOW

    # Client Portal sees read-only Agency Offers without sensitive CTC breakup / IP / KYC
    cl_offers = client.get("/api/v1/client/offers/", **h_client_a)
    assert cl_offers.status_code == 200
    rows = cl_offers.json()
    assert len(rows) >= 2
    for row in rows:
        assert "ctc_breakup" not in row
        assert "annual_ctc_inr" not in row
        assert "accepted_ip" not in row

    # Cross-tenant isolation: Company B Admin gets 404 on Company A offers/docs; Celery raises PermissionError  # noqa: E501
    assert client.get(f"/api/v1/offers/{off2_id}/", **h_admin_b).status_code == 404
    doc2 = OnboardingDocument.objects.filter(offer_id=off2_id).first()
    assert doc2 is not None
    assert (
        client.post(
            f"/api/v1/onboarding/documents/{doc2.id}/review/",
            data=json.dumps({"decision": "verified"}),
            content_type="application/json",
            **h_admin_b,
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/candidate/offers/{off2_id}/pdf/", **h_c1).status_code == 404

    with pytest.raises(PermissionError, match="Cross-tenant"):
        send_offer_notification_task(
            company_id=str(company_b.id),
            offer_id=str(off2_id),
        )
