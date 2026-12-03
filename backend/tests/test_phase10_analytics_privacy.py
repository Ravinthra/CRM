"""Phase 10 Analytics, Cost-per-Hire, Excel/PDF Exports, MySQL Views & DPDP Hardening tests."""

from __future__ import annotations

import io
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.utils import timezone
from openpyxl import load_workbook

from apps.accounts.models import User
from apps.ai_gateway.models import AIEvaluation
from apps.aptitude.models import (
    AptitudeTest,
    AttemptStatus,
    IntegrityReviewStatus,
    ProctoringViolation,
    TestAttempt,
    ViolationType,
)
from apps.aptitude.storage import store_proctoring_bytes
from apps.candidates.models import ScreeningOutcome, ScreeningResult
from apps.core.messaging import TEST_OUTBOX
from apps.core.storage import get_tenant_storage_root
from apps.interviews.models import (
    Interview,
    InterviewRecording,
    InterviewScorecard,
    InterviewStatus,
    InterviewTranscript,
)
from apps.interviews.storage import store_interview_recording_bytes
from apps.jobs.models import ApplicationStatus, Job, JobStatus
from apps.jobs.services import submit_application
from apps.offers.models import OfferLetter, OfferStatus, OnboardingRecord
from apps.privacy.models import CandidateDeletionRequest, RetentionRunLog
from apps.tenants.models import AuditLog, Company, Notification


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


@pytest.fixture
def phase10_tenants(db):
    call_command("seed_synthetic_data")
    return {
        "company_a": Company.objects.get(slug="acme-staffing-synth"),
        "company_b": Company.objects.get(slug="horizon-tech-synth"),
        "password": "SynthDemo@2026!",
    }


@pytest.mark.django_db
def test_analytics_kpis_filters_reconciliation_sql_views_and_exports(
    client, phase10_tenants
) -> None:
    company_a = phase10_tenants["company_a"]
    pw = phase10_tenants["password"]

    hr_mgr = _login_staff(client, "hrmanager@acme.example.test", pw)
    management = _login_staff(client, "management@acme.example.test", pw)
    recruiter = _login_staff(client, "recruiter@acme.example.test", pw)
    h_hr = _auth_headers(hr_mgr["access"])
    h_mgmt = _auth_headers(management["access"])
    h_rec = _auth_headers(recruiter["access"])

    rec_user = User.objects.get(company=company_a, email="recruiter@acme.example.test")
    job = Job.objects.filter(company=company_a, status=JobStatus.OPEN).first()
    assert job is not None
    job.created_by = rec_user
    job.save(update_fields=["created_by"])

    app1 = submit_application(
        job=job,
        full_name="Meenakshi Analytics Synth",
        email="p10.joined@example.test",
        phone="+919000010101",
        source_code="linkedin_feed",
        consent_accepted=True,
    )
    app1.status = ApplicationStatus.JOINED
    app1.save(update_fields=["status", "updated_at"])

    app2 = submit_application(
        job=job,
        full_name="Karthik Flagged Synth",
        email="p10.flagged@example.test",
        phone="+919000010102",
        source_code="career_page",
        consent_accepted=True,
    )
    app2.status = ApplicationStatus.UNDER_INTEGRITY_REVIEW
    app2.save(update_fields=["status", "updated_at"])

    ScreeningResult.objects.create(
        company=company_a,
        job=job,
        application=app1,
        candidate=app1.candidate,
        model_version="mock-v1",
        match_score=88.0,
        reason_summary="Strong match",
        recommended_outcome=ScreeningOutcome.SHORTLISTED,
        final_outcome=ScreeningOutcome.SHORTLISTED,
    )

    apt = AptitudeTest.objects.filter(company=company_a).first()
    TestAttempt.objects.create(
        company=company_a,
        test=apt,
        application=app1,
        candidate=app1.candidate,
        invite_token="p10-tok-1",
        invite_expires_at=timezone.now() + timedelta(days=2),
        status=AttemptStatus.SUBMITTED,
        score_percentage=84.0,
        integrity_score=100.0,
        passed=True,
    )
    TestAttempt.objects.create(
        company=company_a,
        test=apt,
        application=app2,
        candidate=app2.candidate,
        invite_token="p10-tok-2",
        invite_expires_at=timezone.now() + timedelta(days=2),
        status=AttemptStatus.FROZEN,
        score_percentage=72.0,
        integrity_score=55.0,
        is_flagged=True,
        integrity_review_status=IntegrityReviewStatus.PENDING_REVIEW,
        passed=False,
    )

    hr_user = User.objects.get(company=company_a, email="hrmanager@acme.example.test")
    off = OfferLetter.objects.create(
        company=company_a,
        application=app1,
        candidate=app1.candidate,
        job=job,
        created_by=hr_user,
        approved_by=hr_user,
        status=OfferStatus.ACCEPTED,
        designation="Platform Engineer",
        work_location="Chennai",
        joining_date=timezone.localdate(),
        annual_ctc_inr=2000000,
        terms_and_conditions="Standard terms.",
        approved_at=timezone.now(),
        sent_at=timezone.now() - timedelta(days=2),
        accepted_at=timezone.now() - timedelta(days=1),
    )
    OnboardingRecord.objects.create(
        company=company_a,
        application=app1,
        candidate=app1.candidate,
        offer=off,
        expected_joining_date=timezone.localdate(),
        joining_status=OnboardingRecord.JoiningStatus.JOINED,
        joined_at=app1.created_at + timedelta(days=14),
        confirmed_by=hr_user,
    )

    AIEvaluation.objects.create(
        company=company_a,
        module="screening",
        operation="evaluate_resume",
        target_type="Application",
        target_id=str(app1.id),
        model_version="mock-v1",
        estimated_cost_inr=Decimal("125.5000"),
    )

    # Management read-only check: cannot write costs or trigger management jobs
    assert (
        client.post(
            "/api/v1/analytics/costs/",
            data=json.dumps(
                {
                    "job_id": str(job.id),
                    "category": "agency_fee",
                    "description": "Blocked management write",
                    "amount_inr": 5000,
                }
            ),
            content_type="application/json",
            **h_mgmt,
        ).status_code
        == 403
    )

    cost_resp = client.post(
        "/api/v1/analytics/costs/",
        data=json.dumps(
            {
                "job_id": str(job.id),
                "source_code": "linkedin_feed",
                "category": "job_board",
                "description": "LinkedIn Promoted Listing",
                "amount_inr": 15000,
            }
        ),
        content_type="application/json",
        **h_rec,
    )
    assert cost_resp.status_code == 201, cost_resp.content

    dash_resp = client.get("/api/v1/analytics/dashboard/", **h_mgmt)
    assert dash_resp.status_code == 200, dash_resp.content
    data = dash_resp.json()

    assert data["kpis"]["open_jobs"] >= 1
    assert data["kpis"]["total_applications"] >= 2
    assert data["kpis"]["integrity_flags_pending_review"] >= 1
    assert data["joinings"]["joined"] >= 1
    assert data["time_to_hire"]["avg_days"] >= 13.0
    assert data["cost_per_hire"]["ledger_cost_inr"] >= 40000
    assert data["cost_per_hire"]["total_ai_cost_inr"] >= 125.5

    # Filters narrow down accurately
    filtered = client.get(
        f"/api/v1/analytics/dashboard/?source_code=linkedin_feed&job_id={job.id}",
        **h_mgmt,
    ).json()
    assert filtered["kpis"]["total_applications"] == 1
    assert filtered["joinings"]["joined"] == 1

    # Reconciliation passes against SQL source tables and MySQL views
    rec_resp = client.get("/api/v1/analytics/reconcile/", **h_mgmt)
    assert rec_resp.status_code == 200
    rec_json = rec_resp.json()
    assert rec_json["is_reconciled"] is True

    if connection.vendor in {"postgresql", "mysql"}:
        with connection.cursor() as cursor:
            for view_name in (
                "v_report_job_funnel",
                "v_report_source_quality",
                "v_report_recruiter_performance",
            ):
                if connection.vendor == "postgresql":
                    cursor.execute(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = current_schema() AND table_name = %s",
                        [view_name],
                    )
                    col_names = {row[0] for row in cursor.fetchall()}
                else:
                    cursor.execute(f"SHOW COLUMNS FROM {view_name}")
                    col_names = {row[0] for row in cursor.fetchall()}
                assert col_names.isdisjoint(
                    {
                        "email",
                        "email_encrypted",
                        "email_hmac",
                        "phone_encrypted",
                        "phone_hmac",
                        "annual_ctc_inr",
                    }
                )
                if view_name == "v_report_job_funnel":
                    assert {"company_id", "job_id", "total_applications", "joined_count"}.issubset(
                        col_names
                    )
        assert any(c["metric"] == "sql_view_v_report_job_funnel_apps" for c in rec_json["checks"])

    # Excel (.xlsx) & PDF exports via Management dashboards.export (NO candidate PII)
    xlsx_resp = client.get("/api/v1/analytics/export/?export_format=xlsx", **h_mgmt)
    assert xlsx_resp.status_code == 200
    assert (
        xlsx_resp["Content-Type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    wb = load_workbook(io.BytesIO(xlsx_resp.content))
    assert "Executive KPIs" in wb.sheetnames
    assert "Pipeline Funnel" in wb.sheetnames
    assert "Cost Breakdown" in wb.sheetnames
    raw_cells_str = " ".join(
        str(cell.value)
        for ws in wb.worksheets
        for row in ws.iter_rows()
        for cell in row
        if cell.value is not None
    )
    assert "p10.joined@example.test" not in raw_cells_str
    assert "9000010101" not in raw_cells_str

    pdf_resp = client.get("/api/v1/analytics/export/?export_format=pdf", **h_hr)
    assert pdf_resp.status_code == 200
    assert pdf_resp["Content-Type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")
    assert AuditLog.objects.filter(
        company=company_a, action="analytics.exported"
    ).exists()


@pytest.mark.django_db
def test_analytics_scopes_client_boundary_and_daily_management_summary(
    client, phase10_tenants
) -> None:
    company_a = phase10_tenants["company_a"]
    pw = phase10_tenants["password"]

    hr_mgr = _login_staff(client, "hrmanager@acme.example.test", pw)
    recruiter = _login_staff(client, "recruiter@acme.example.test", pw)
    interviewer = _login_staff(client, "interviewer@acme.example.test", pw)
    management = _login_staff(client, "management@acme.example.test", pw)
    client_auth = _login_client_otp(client, company_a.slug, "client@acme.example.test")

    h_hr = _auth_headers(hr_mgr["access"])
    h_rec = _auth_headers(recruiter["access"])
    h_int = _auth_headers(interviewer["access"])
    h_mgmt = _auth_headers(management["access"])
    h_client = _auth_headers(client_auth["access"])

    hr_user = User.objects.get(company=company_a, email="hrmanager@acme.example.test")
    agency_job = Job.objects.create(
        company=company_a,
        created_by=hr_user,
        title="Agency Analytics Mandate",
        slug="agency-analytics-mandate",
        description="Agency scoped job.",
        location="Bengaluru",
        is_agency_job=True,
        status=JobStatus.OPEN,
    )
    submit_application(
        job=agency_job,
        full_name="Sonia Client Scope Synth",
        email="p10.agency@example.test",
        phone="+919000010111",
        consent_accepted=True,
    )

    # Recruiter scope="own" excludes HR-owned agency_job; Client sees ONLY agency jobs
    rec_dash = client.get("/api/v1/analytics/dashboard/", **h_rec)
    assert rec_dash.status_code == 200
    assert rec_dash.json()["scope"] == "own"

    int_dash = client.get("/api/v1/analytics/dashboard/", **h_int)
    assert int_dash.status_code == 200
    assert int_dash.json()["scope"] == "own"

    client_dash = client.get("/api/v1/client/analytics/", **h_client)
    assert client_dash.status_code == 200
    assert client_dash.json()["kpis"]["total_applications"] == 1

    # Client blocked from staff analytics; Candidate blocked from both
    assert client.get("/api/v1/analytics/dashboard/", **h_client).status_code == 403
    cand_auth = _login_candidate_otp(client, company_a.slug, "p10.agency@example.test")
    h_cand = _auth_headers(cand_auth["access"])
    assert client.get("/api/v1/analytics/dashboard/", **h_cand).status_code == 403
    assert client.get("/api/v1/client/analytics/", **h_cand).status_code == 403

    # Daily management summary: Management blocked 403, HR Manager dispatches idempotently
    assert client.post("/api/v1/analytics/daily-summary/", **h_mgmt).status_code == 403
    TEST_OUTBOX.clear()
    sum_resp = client.post("/api/v1/analytics/daily-summary/", **h_hr)
    assert sum_resp.status_code == 200
    assert sum_resp.json()["sent_count"] >= 2  # Management + Admin
    assert len(TEST_OUTBOX) >= 2
    assert Notification.objects.filter(
        company=company_a, title__startswith="Daily Hiring Summary"
    ).exists()


@pytest.mark.django_db
def test_dpdp_retention_purge_retains_scores_and_candidate_export_deletion(
    client, phase10_tenants
) -> None:
    company_a = phase10_tenants["company_a"]
    pw = phase10_tenants["password"]

    admin_a = _login_staff(client, "admin@acme.example.test", pw)
    admin_b = _login_staff(client, "admin@horizon.example.test", pw)
    hr_a = _login_staff(client, "hrmanager@acme.example.test", pw)
    h_admin_a = _auth_headers(admin_a["access"])
    h_admin_b = _auth_headers(admin_b["access"])
    h_hr_a = _auth_headers(hr_a["access"])

    job = Job.objects.filter(company=company_a, status=JobStatus.OPEN).first()
    cv_file = SimpleUploadedFile(
        "p10-dpdp-cv.pdf",
        b"%PDF-1.4\n%dpdp-cv\n",
        content_type="application/pdf",
    )
    cand_email = "p10.dpdp@example.test"
    app = submit_application(
        job=job,
        full_name="Lakshmi DPDP Synth",
        email=cand_email,
        phone="+919000010202",
        consent_accepted=True,
        cv_file=cv_file,
    )
    cv_rel_path = app.cv_file_path

    apt = AptitudeTest.objects.filter(company=company_a).first()
    id_asset = store_proctoring_bytes(
        company_id=str(company_a.id),
        attempt_id="p10-id-1",
        filename="id.png",
        content_type="image/png",
        raw_bytes=b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR",
    )
    attempt = TestAttempt.objects.create(
        company=company_a,
        test=apt,
        application=app,
        candidate=app.candidate,
        invite_token="p10-ret-tok",
        invite_expires_at=timezone.now() + timedelta(days=1),
        status=AttemptStatus.SUBMITTED,
        score_percentage=76.0,
        integrity_score=90.0,
        violation_count=1,
        passed=True,
        id_photo_path=id_asset.relative_path,
    )
    clip_asset = store_proctoring_bytes(
        company_id=str(company_a.id),
        attempt_id="p10-clip-1",
        filename="clip.png",
        content_type="image/png",
        raw_bytes=b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR",
    )
    violation = ProctoringViolation.objects.create(
        company=company_a,
        attempt=attempt,
        violation_type=ViolationType.TAB_SWITCH,
        strike_number=1,
        points_deducted=10,
        evidence_file_path=clip_asset.relative_path,
        evidence_content_type="image/png",
        evidence_size_bytes=clip_asset.size_bytes,
    )

    # Backdate attempt + violation older than 90-day retention window
    aged_dt = timezone.now() - timedelta(days=95)
    TestAttempt.objects.filter(id=attempt.id).update(created_at=aged_dt)
    ProctoringViolation.objects.filter(id=violation.id).update(created_at=aged_dt)

    # Aged & fresh Round 1 interview recordings
    hr_user = User.objects.get(company=company_a, email="hrmanager@acme.example.test")
    iv = Interview.objects.create(
        company=company_a,
        application=app,
        job=job,
        candidate=app.candidate,
        interviewer=hr_user,
        scheduled_by=hr_user,
        title="DPDP Retention Interview",
        question_count=8,
        duration_minutes=20,
        status=InterviewStatus.COMPLETED,
        recording_consent_accepted=True,
        passed=True,
    )
    InterviewTranscript.objects.create(
        company=company_a,
        interview=iv,
        full_transcript_text="Candidate explained Django migrations clearly.",
    )
    InterviewScorecard.objects.create(
        company=company_a,
        interview=iv,
        technical_score=85.0,
        problem_solving_score=80.0,
        practical_score=82.0,
        communication_score=88.0,
        confidence_score=84.0,
        weighted_total_score=83.4,
        passed=True,
        summary_reason="Passed Round 1",
        model_version="mock-v1",
    )
    old_rec_asset = store_interview_recording_bytes(
        company_id=str(company_a.id),
        interview_id=str(iv.id),
        filename="old-rec.webm",
        content_type="video/webm",
        raw_bytes=b"\x1a\x45\xdf\xa3mock-old-webm",
    )
    old_rec = InterviewRecording.objects.create(
        company=company_a,
        interview=iv,
        file_path=old_rec_asset.relative_path,
        content_type="video/webm",
        size_bytes=old_rec_asset.size_bytes,
    )
    InterviewRecording.objects.filter(id=old_rec.id).update(created_at=aged_dt)

    fresh_rec_asset = store_interview_recording_bytes(
        company_id=str(company_a.id),
        interview_id=str(iv.id),
        filename="fresh-rec.webm",
        content_type="video/webm",
        raw_bytes=b"\x1a\x45\xdf\xa3mock-fresh-webm",
    )
    fresh_rec = InterviewRecording.objects.create(
        company=company_a,
        interview=iv,
        file_path=fresh_rec_asset.relative_path,
        content_type="video/webm",
        size_bytes=fresh_rec_asset.size_bytes,
    )

    root_a = get_tenant_storage_root(str(company_a.id))
    assert (root_a / old_rec_asset.relative_path.split("/", 1)[1]).exists()
    assert (root_a / clip_asset.relative_path.split("/", 1)[1]).exists()

    # Run retention purge
    purge_resp = client.post("/api/v1/privacy/retention/purge/", **h_admin_a)
    assert purge_resp.status_code == 200, purge_resp.content
    purge_data = purge_resp.json()
    assert purge_data["recordings_purged"] == 1
    assert purge_data["proctoring_clips_purged"] == 1
    assert purge_data["id_photos_purged"] == 1

    # Aged media unlinked from disk & cleared from models, while fresh media & scores stay!
    assert not (root_a / old_rec_asset.relative_path.split("/", 1)[1]).exists()
    assert not (root_a / clip_asset.relative_path.split("/", 1)[1]).exists()
    assert (root_a / fresh_rec_asset.relative_path.split("/", 1)[1]).exists()

    attempt.refresh_from_db()
    assert attempt.score_percentage == 76.0
    assert attempt.integrity_score == 90.0
    assert attempt.id_photo_path == ""
    assert InterviewScorecard.objects.filter(interview=iv).exists()

    # Purged recording download returns 404
    assert (
        client.get(
            f"/api/v1/interviews/{iv.id}/recording/?recording_id={old_rec.id}", **h_hr_a
        ).status_code
        == 404
    )

    # Privacy status isolated to Company A (Company B sees zero Company A logs)
    assert len(client.get("/api/v1/privacy/status/", **h_admin_b).json()["retention_runs"]) == 0
    assert len(client.get("/api/v1/privacy/status/", **h_admin_a).json()["retention_runs"]) >= 1

    # Candidate self-service DPDP Export
    cand_auth = _login_candidate_otp(client, company_a.slug, cand_email)
    h_cand = _auth_headers(cand_auth["access"])
    exp_resp = client.get("/api/v1/candidate/privacy/export/", **h_cand)
    assert exp_resp.status_code == 200
    assert exp_resp["Content-Type"] == "application/json"
    exp_json = json.loads(exp_resp.content.decode("utf-8"))
    assert exp_json["account"]["email"] == cand_email
    assert exp_json["candidate_profiles"][0]["phone"] == "+919000010202"
    assert exp_json["candidate_profiles"][0]["aptitude_attempts"][0]["score_percentage"] == 76.0

    # Candidate self-service Deletion/Anonymization requires confirm=True & written reason
    assert (
        client.post(
            "/api/v1/candidate/privacy/delete-request/",
            data=json.dumps({"confirm": False, "reason": "Test"}),
            content_type="application/json",
            **h_cand,
        ).status_code
        == 400
    )
    del_resp = client.post(
        "/api/v1/candidate/privacy/delete-request/",
        data=json.dumps({"confirm": True, "reason": "Remove personal data after job close."}),
        content_type="application/json",
        **h_cand,
    )
    assert del_resp.status_code == 200, del_resp.content
    assert del_resp.json()["files_removed_count"] >= 2  # CV + remaining fresh recording

    # Candidate PII anonymized, CV/media removed, login disabled, audit & deletion request saved
    app.candidate.refresh_from_db()
    assert app.candidate.full_name.startswith("Deleted Candidate")
    assert app.candidate.email.endswith("@anonymized.invalid")
    assert app.candidate.phone_encrypted == ""
    assert not (root_a / cv_rel_path.split("/", 1)[1]).exists()
    assert not (root_a / fresh_rec_asset.relative_path.split("/", 1)[1]).exists()
    fresh_rec.refresh_from_db()
    assert fresh_rec.file_path == ""
    assert CandidateDeletionRequest.objects.filter(company=company_a).count() >= 1
    assert RetentionRunLog.objects.filter(company=company_a).count() >= 1

    # Deleted user JWT token rejected on /api/v1/auth/me/
    assert client.get("/api/v1/auth/me/", **h_cand).status_code == 401


@pytest.mark.django_db
def test_security_headers_and_cross_tenant_privacy_cost_isolation(
    client, phase10_tenants
) -> None:
    company_a = phase10_tenants["company_a"]
    pw = phase10_tenants["password"]

    admin_b = _login_staff(client, "admin@horizon.example.test", pw)
    h_admin_b = _auth_headers(admin_b["access"])

    status_resp = client.get("/api/v1/system/status/")
    assert status_resp.status_code == 200
    assert status_resp["X-Frame-Options"] == "DENY"
    assert status_resp["X-Content-Type-Options"] == "nosniff"

    # Company B never sees Company A jobs or costs when creating or reading
    job_a = Job.objects.filter(company=company_a).first()
    cross_cost = client.post(
        "/api/v1/analytics/costs/",
        data=json.dumps(
            {
                "job_id": str(job_a.id),
                "category": "other",
                "description": "Cross tenant job link attempt",
                "amount_inr": 1000,
            }
        ),
        content_type="application/json",
        **h_admin_b,
    )
    assert cross_cost.status_code == 404
