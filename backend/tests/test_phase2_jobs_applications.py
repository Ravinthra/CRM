"""Phase 2 M2 verification: jobs, approval, publishing, feeds, CV upload, duplicate checks."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from apps.accounts.models import PortalType, User
from apps.accounts.tokens import issue_portal_tokens
from apps.candidates.models import Candidate
from apps.core.messaging import TEST_OUTBOX
from apps.jobs.models import Application, Job
from apps.jobs.tasks import notify_application_received_task, notify_job_published_task
from apps.tenants.models import AuditLog, Company


def _auth_headers(token: str) -> dict[str, str]:
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _login_staff(client, email: str, password: str = "SynthDemo@2026!") -> dict:  # noqa: S107
    resp = client.post(
        "/api/v1/auth/staff/login/",
        data=json.dumps({"email": email, "password": password}),
        content_type="application/json",
    )
    assert resp.status_code == 200, resp.content
    return resp.json()


def _make_pdf_bytes(label: str = "Synthetic Resume") -> bytes:
    return f"%PDF-1.4\n1 0 obj\n<< /Title ({label}) >>\nendobj\n%%EOF\n".encode()


def _make_docx_bytes(text: str = "Synthetic DOCX CV") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", f"<w:document>{text}</w:document>")
    return buf.getvalue()


@pytest.fixture
def phase2_tenants(db):
    TEST_OUTBOX.clear()
    call_command("seed_synthetic_data")
    return {
        "company_a": Company.objects.get(slug="acme-staffing-synth"),
        "company_b": Company.objects.get(slug="horizon-tech-synth"),
    }


@pytest.mark.django_db
def test_job_lifecycle_approval_publishing_feeds_and_rbac_scopes(client, phase2_tenants) -> None:
    company_a = phase2_tenants["company_a"]
    company_b = phase2_tenants["company_b"]

    recruiter_a = _login_staff(client, "recruiter@acme.example.test")
    hr_a = _login_staff(client, "hrmanager@acme.example.test")
    admin_a = _login_staff(client, "admin@acme.example.test")
    admin_b = _login_staff(client, "admin@horizon.example.test")

    # Recruiter creates a Draft job with custom rounds & annual INR CTC
    create_resp = client.post(
        "/api/v1/jobs/",
        data=json.dumps(
            {
                "title": "Backend Django Architect",
                "department": "Platform",
                "description": "Design secure multi-tenant Django APIs.",
                "skills_json": ["Python", "Django", "MySQL 8"],
                "min_experience_years": 4,
                "max_experience_years": 8,
                "qualification": "B.Tech CS",
                "salary_min_inr": 1800000,
                "salary_max_inr": 3000000,
                "location": "Bengaluru",
                "openings_count": 2,
                "is_agency_job": True,
                "rounds": [
                    {
                        "round_number": 1,
                        "round_type": "screening",
                        "name": "AI Screening",
                        "pass_mark": 60,
                        "duration_minutes": 0,
                    },
                    {
                        "round_number": 2,
                        "round_type": "round_2_practical",
                        "name": "Coding Assessment",
                        "pass_mark": 65,
                        "duration_minutes": 60,
                    },
                ],
            }
        ),
        content_type="application/json",
        **_auth_headers(recruiter_a["access"]),
    )
    assert create_resp.status_code == 201, create_resp.content
    job_data = create_resp.json()
    job_id = job_data["id"]
    job_slug = job_data["slug"]
    assert job_data["status"] == "draft"
    assert job_data["salary_max_inr"] == 3000000
    assert len(job_data["rounds"]) == 2

    # Draft job MUST NOT appear on public career page or feeds
    pub_before = client.get(f"/api/v1/careers/{company_a.slug}/jobs/").json()
    assert all(j["id"] != job_id for j in pub_before)

    # Recruiter submits for approval -> pending_approval
    sub_resp = client.post(
        f"/api/v1/jobs/{job_id}/submit-approval/",
        data=json.dumps({"reason": "Ready for HR review"}),
        content_type="application/json",
        **_auth_headers(recruiter_a["access"]),
    )
    assert sub_resp.status_code == 200
    assert sub_resp.json()["status"] == "pending_approval"

    # Recruiter does NOT have jobs.approve permission -> 403
    rec_approve = client.post(
        f"/api/v1/jobs/{job_id}/approve/",
        data=json.dumps({"reason": "Self approve attempt"}),
        content_type="application/json",
        **_auth_headers(recruiter_a["access"]),
    )
    assert rec_approve.status_code == 403

    # HR Manager approves & publishes -> open
    hr_approve = client.post(
        f"/api/v1/jobs/{job_id}/approve/",
        data=json.dumps({"reason": "Approved by HR Manager"}),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    assert hr_approve.status_code == 200
    assert hr_approve.json()["status"] == "open"
    assert hr_approve.json()["approved_by_email"] == "hrmanager@acme.example.test"

    # Now appears on public career page, JSON feed, and XML feed for Company A only
    pub_after = client.get(f"/api/v1/careers/{company_a.slug}/jobs/").json()
    assert any(j["slug"] == job_slug for j in pub_after)
    assert all(j["company_slug"] == company_a.slug for j in pub_after)

    feed_json = client.get(f"/api/v1/careers/{company_a.slug}/feeds/jobs.json")
    assert feed_json.status_code == 200
    assert any(j["slug"] == job_slug for j in feed_json.json())

    feed_xml = client.get(f"/api/v1/careers/{company_a.slug}/feeds/jobs.xml")
    assert feed_xml.status_code == 200
    assert job_slug.encode("utf-8") in feed_xml.content

    # Company B cannot access or mutate Company A's job
    assert client.get(f"/api/v1/jobs/{job_id}/", **_auth_headers(admin_b["access"])).status_code == 404  # noqa: E501
    assert (
        client.post(
            f"/api/v1/jobs/{job_id}/status/",
            data=json.dumps({"status": "on_hold"}),
            content_type="application/json",
            **_auth_headers(admin_b["access"]),
        ).status_code
        == 404
    )

    # Recruiter `own` scope check: Admin creates a job -> Recruiter A cannot see Admin's job
    admin_job = client.post(
        "/api/v1/jobs/",
        data=json.dumps(
            {
                "title": "Admin Exclusive Role",
                "description": "Created by Admin",
                "location": "Remote",
            }
        ),
        content_type="application/json",
        **_auth_headers(admin_a["access"]),
    ).json()
    assert (
        client.get(
            f"/api/v1/jobs/{admin_job['id']}/",
            **_auth_headers(recruiter_a["access"]),
        ).status_code
        == 404
    )

    # Client portal can approve a pending_approval agency job
    agency_draft = client.post(
        "/api/v1/jobs/",
        data=json.dumps(
            {
                "title": "Client Agency Cloud Role",
                "description": "Agency requisition",
                "location": "Pune",
                "is_agency_job": True,
            }
        ),
        content_type="application/json",
        **_auth_headers(recruiter_a["access"]),
    ).json()
    client.post(
        f"/api/v1/jobs/{agency_draft['id']}/submit-approval/",
        data=json.dumps({"reason": "Client review"}),
        content_type="application/json",
        **_auth_headers(recruiter_a["access"]),
    )
    client_user = User.objects.get(
        company=company_a, email="client@acme.example.test", portal_type=PortalType.CLIENT
    )
    client_token = issue_portal_tokens(client_user, PortalType.CLIENT)["access"]
    assert client.get("/api/v1/client/jobs/", **_auth_headers(client_token)).status_code == 200
    client_approve = client.post(
        f"/api/v1/client/jobs/{agency_draft['id']}/approve/",
        data=json.dumps({"reason": "Client signed off"}),
        content_type="application/json",
        **_auth_headers(client_token),
    )
    assert client_approve.status_code == 200
    assert client_approve.json()["status"] == "open"
    # Client cannot access staff jobs endpoint
    assert client.get("/api/v1/jobs/", **_auth_headers(client_token)).status_code == 403

    # Company B client cannot approve Company A job
    client_b = User.objects.get(
        company=company_b, email="client@horizon.example.test", portal_type=PortalType.CLIENT
    )
    client_b_token = issue_portal_tokens(client_b, PortalType.CLIENT)["access"]
    assert (
        client.post(
            f"/api/v1/client/jobs/{agency_draft['id']}/approve/",
            data=json.dumps({"reason": "Cross-tenant"}),
            content_type="application/json",
            **_auth_headers(client_b_token),
        ).status_code
        == 404
    )


@pytest.mark.django_db
def test_career_apply_cv_security_duplicate_detection_bulk_and_email_ingestion(
    client, phase2_tenants
) -> None:
    company_a = phase2_tenants["company_a"]
    company_b = phase2_tenants["company_b"]

    hr_a = _login_staff(client, "hrmanager@acme.example.test")
    admin_b = _login_staff(client, "admin@horizon.example.test")

    job1 = Job.objects.get(company=company_a, slug="senior-python-engineer-acme")
    # Create & publish a second open job in Company A to verify cross-job duplicate linking
    job2_resp = client.post(
        "/api/v1/jobs/",
        data=json.dumps(
            {
                "title": "QA Automation Lead",
                "description": "Playwright and pytest automation.",
                "location": "Chennai",
            }
        ),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    ).json()
    client.post(
        f"/api/v1/jobs/{job2_resp['id']}/submit-approval/",
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    job2_slug = client.post(
        f"/api/v1/jobs/{job2_resp['id']}/approve/",
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    ).json()["slug"]

    # Reject spoofed PDF (HTML payload disguised as .pdf)
    spoofed = SimpleUploadedFile("evil.pdf", b"<script>alert(1)</script>", content_type="application/pdf")  # noqa: E501
    bad_upload = client.post(
        f"/api/v1/careers/{company_a.slug}/jobs/{job1.slug}/apply/",
        data={
            "full_name": "Bad Upload",
            "email": "spoof@synth-crm.invalid",
            "phone": "9000011111",
            "consent_accepted": "true",
            "cv_file": spoofed,
        },
    )
    assert bad_upload.status_code == 400

    # Reject missing DPDP consent
    no_consent = client.post(
        f"/api/v1/careers/{company_a.slug}/jobs/{job1.slug}/apply/",
        data={
            "full_name": "No Consent",
            "email": "noconsent@synth-crm.invalid",
            "phone": "9000011112",
            "consent_accepted": "false",
        },
    )
    assert no_consent.status_code == 400

    # Valid application #1 (10-digit phone -> normalized to +91 and encrypted at rest)
    pdf1 = SimpleUploadedFile("ananya_cv.pdf", _make_pdf_bytes("Ananya"), content_type="application/pdf")  # noqa: E501
    apply1 = client.post(
        f"/api/v1/careers/{company_a.slug}/jobs/{job1.slug}/apply/",
        data={
            "full_name": "Ananya Synth",
            "email": "ananya.dup@synth-crm.invalid",
            "phone": "9000099887",
            "consent_accepted": "true",
            "cv_file": pdf1,
        },
    )
    assert apply1.status_code == 201, apply1.content
    app1_json = apply1.json()
    cand_id = app1_json["candidate_id"]
    app1_id = app1_json["id"]
    assert app1_json["duplicate_detected"] is False
    assert app1_json["candidate_phone_masked"] == "+91******9887"
    assert app1_json["has_cv"] is True

    cand_obj = Candidate.objects.get(id=cand_id)
    assert "9000099887" not in cand_obj.phone_encrypted
    assert cand_obj.get_phone_decrypted() == "+919000099887"

    # Re-applying to SAME job with same email -> 409 Conflict linking same candidate & application
    dup_same_job = client.post(
        f"/api/v1/careers/{company_a.slug}/jobs/{job1.slug}/apply/",
        data={
            "full_name": "Ananya Synth",
            "email": "ANANYA.DUP@synth-crm.invalid",
            "phone": "+91 90000 99887",
            "consent_accepted": "true",
        },
    )
    assert dup_same_job.status_code == 409
    assert dup_same_job.json()["candidate_id"] == cand_id
    assert dup_same_job.json()["application_id"] == app1_id

    # Applying to Job 2 with DIFFERENT email but SAME normalized +91 phone -> duplicate linked!
    docx2 = SimpleUploadedFile(
        "ananya_v2.docx",
        _make_docx_bytes("Ananya DOCX"),
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    apply2 = client.post(
        f"/api/v1/careers/{company_a.slug}/jobs/{job2_slug}/apply/",
        data={
            "full_name": "Ananya Alt Email",
            "email": "ananya.alt@synth-crm.invalid",
            "phone": "09000099887",
            "consent_accepted": "true",
            "cv_file": docx2,
        },
    )
    assert apply2.status_code == 201, apply2.content
    app2_json = apply2.json()
    assert app2_json["candidate_id"] == cand_id
    assert app2_json["duplicate_detected"] is True
    assert "phone" in app2_json["duplicate_match_reason"].lower()

    # Applying with same email to Company B creates an ISOLATED Company B candidate
    job_b = Job.objects.get(company=company_b, slug="senior-python-engineer-horizon")
    apply_b = client.post(
        f"/api/v1/careers/{company_b.slug}/jobs/{job_b.slug}/apply/",
        data={
            "full_name": "Ananya Synth",
            "email": "ananya.dup@synth-crm.invalid",
            "phone": "+919000099887",
            "consent_accepted": "true",
        },
    )
    assert apply_b.status_code == 201
    assert apply_b.json()["candidate_id"] != cand_id
    assert apply_b.json()["duplicate_detected"] is False

    # Private CV download & signed token + cross-tenant 404 isolation
    dl_ok = client.get(f"/api/v1/applications/{app1_id}/cv/", **_auth_headers(hr_a["access"]))
    assert dl_ok.status_code == 200
    assert dl_ok.content.startswith(b"%PDF-")

    link_resp = client.get(
        f"/api/v1/applications/{app1_id}/cv/?issue_link=true",
        **_auth_headers(hr_a["access"]),
    )
    assert link_resp.status_code == 200
    signed_url = link_resp.json()["download_url"]
    assert client.get(signed_url, **_auth_headers(hr_a["access"])).status_code == 200
    assert AuditLog.objects.filter(company=company_a, action="cv.downloaded").exists()

    # Company B admin cannot download Company A CV
    assert (
        client.get(
            f"/api/v1/applications/{app1_id}/cv/",
            **_auth_headers(admin_b["access"]),
        ).status_code
        == 404
    )

    # Bulk CV upload on Job 2 (1 new valid PDF + 1 invalid non-PDF)
    bulk_pdf = SimpleUploadedFile("kiran_cv.pdf", _make_pdf_bytes("Kiran"), content_type="application/pdf")  # noqa: E501
    bad_file = SimpleUploadedFile("script.txt", b"not a pdf", content_type="text/plain")
    bulk_resp = client.post(
        f"/api/v1/jobs/{job2_resp['id']}/applications/bulk-upload/",
        data={
            "files": [bulk_pdf, bad_file],
            "candidates_meta": json.dumps(
                [
                    {
                        "full_name": "Kiran Bulk Synth",
                        "email": "kiran.bulk@synth-crm.invalid",
                        "phone": "9000055566",
                    }
                ]
            ),
        },
        **_auth_headers(hr_a["access"]),
    )
    assert bulk_resp.status_code == 200
    assert bulk_resp.json()["created_count"] == 1
    assert bulk_resp.json()["skipped_count"] == 1

    # Email ingestion idempotency check
    ingest_payload = {
        "message_id": "<msg-ingest-1001@mail.example.test>",
        "sender_email": "rahul.email@synth-crm.invalid",
        "sender_name": "Rahul Email Synth",
        "subject": f"Application for [job:{job1.slug}]",
        "phone": "+919000044433",
    }
    ing1 = client.post(
        "/api/v1/jobs/ingest/email/",
        data=json.dumps(ingest_payload),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    assert ing1.status_code == 200
    assert ing1.json()["status"] == "processed"
    ing2 = client.post(
        "/api/v1/jobs/ingest/email/",
        data=json.dumps(ingest_payload),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    assert ing2.status_code == 200
    assert ing2.json()["id"] == ing1.json()["id"]

    # Application status history transition
    status_upd = client.patch(
        f"/api/v1/applications/{app1_id}/status/",
        data=json.dumps({"status": "profile_complete", "reason": "Verified initial CV"}),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    assert status_upd.status_code == 200
    assert status_upd.json()["status"] == "profile_complete"
    assert len(status_upd.json()["status_history"]) >= 2

    # Candidate detail endpoint shows linked applications across Job 1 & Job 2
    cand_detail = client.get(
        f"/api/v1/candidates/{cand_id}/",
        **_auth_headers(hr_a["access"]),
    )
    assert cand_detail.status_code == 200
    assert len(cand_detail.json()["applications"]) == 2

    # Celery cross-tenant guard
    app_obj = Application.objects.get(id=app1_id)
    with pytest.raises(PermissionError):
        notify_job_published_task.apply(
            kwargs={"company_id": str(company_b.id), "job_id": str(job1.id)}
        ).get()
    with pytest.raises(PermissionError):
        notify_application_received_task.apply(
            kwargs={"company_id": str(company_b.id), "application_id": str(app_obj.id)}
        ).get()
