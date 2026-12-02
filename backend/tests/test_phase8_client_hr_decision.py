"""Phase 8 M7 Client Portal, Candidate Sharing, Hire Confidence & HR Decision verification."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.accounts.models import PortalType, User
from apps.ai_gateway.models import AIEvaluation
from apps.aptitude.models import AptitudeTest, AttemptStatus, IntegrityReviewStatus, TestAttempt
from apps.assessments.models import AssessmentAttempt, RoleAssessment, RoleTrack
from apps.assessments.models import AttemptStatus as R2AttemptStatus
from apps.candidates.models import ScreeningOutcome, ScreeningResult
from apps.core.messaging import TEST_OUTBOX
from apps.hiring.models import ClientOrganization, HireConfidenceReport, SharedCandidateRecord
from apps.hiring.tasks import (
    notify_client_candidate_shared_task,
    notify_hr_interview_scheduled_task,
)
from apps.interviews.models import (
    Interview,
    InterviewRecording,
    InterviewScorecard,
    InterviewStatus,
    InterviewTranscript,
)
from apps.jobs.models import ApplicationStatus, Job, JobStatus
from apps.jobs.services import submit_application
from apps.tenants.models import AuditLog, Company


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


def _login_client_otp(client, company_slug: str, email: str) -> dict:
    TEST_OUTBOX.clear()
    req = client.post(
        "/api/v1/auth/client/otp/request/",
        data=json.dumps({"company_slug": company_slug, "email": email}),
        content_type="application/json",
    )
    assert req.status_code == 200, req.content
    otp = next(
        m["metadata"]["otp"] for m in reversed(TEST_OUTBOX) if m["to"] == email
    )
    ver = client.post(
        "/api/v1/auth/client/otp/verify/",
        data=json.dumps({"company_slug": company_slug, "email": email, "otp": otp}),
        content_type="application/json",
    )
    assert ver.status_code == 200, ver.content
    return ver.json()


@pytest.fixture
def phase8_tenants(db):
    call_command("seed_synthetic_data")
    return {
        "company_a": Company.objects.get(slug="acme-staffing-synth"),
        "company_b": Company.objects.get(slug="horizon-tech-synth"),
        "password": "SynthDemo@2026!",
    }


def _seed_multi_round_application(*, company: Company, job: Job, email: str, name: str, phone: str):
    app = submit_application(
        job=job,
        full_name=name,
        email=email,
        phone=phone,
        consent_accepted=True,
    )
    recruiter = User.objects.filter(
        company=company, portal_type=PortalType.STAFF, email__startswith="recruiter@"
    ).first() or User.objects.filter(company=company, portal_type=PortalType.STAFF).first()

    ScreeningResult.objects.create(
        company=company,
        job=job,
        application=app,
        candidate=app.candidate,
        model_version="mock-gpt4o-mini-2026-v1",
        match_score=84.0,
        matched_skills_json=["Python", "Django", "MySQL 8"],
        missing_skills_json=["Kubernetes"],
        experience_gap_years=0.0,
        evidence_lines_json=[{"skill": "Django", "line": "5+ years building DRF services"}],
        reason_summary="Strong backend Python/Django alignment.",
        recommended_outcome=ScreeningOutcome.SHORTLISTED,
        final_outcome=ScreeningOutcome.SHORTLISTED,
    )

    apt_test = AptitudeTest.objects.filter(company=company).first()
    if apt_test is None:
        apt_test = AptitudeTest.objects.create(
            company=company,
            job=job,
            created_by=recruiter,
            title="General Aptitude",
            duration_minutes=20,
        )
    TestAttempt.objects.create(
        company=company,
        test=apt_test,
        application=app,
        candidate=app.candidate,
        invited_by=recruiter,
        invite_token=f"tok-{app.id.hex[:12]}",
        invite_expires_at=timezone.now() + timedelta(days=2),
        status=AttemptStatus.SUBMITTED,
        score_percentage=80.0,
        integrity_score=95.0,
        integrity_review_status=IntegrityReviewStatus.CLEARED_VALID,
        passed=True,
    )

    round1 = Interview.objects.create(
        company=company,
        application=app,
        job=job,
        candidate=app.candidate,
        interviewer=recruiter,
        scheduled_by=recruiter,
        title=f"AI Round 1 — {job.title}",
        question_count=8,
        duration_minutes=25,
        status=InterviewStatus.COMPLETED,
        recording_consent_accepted=True,
        recording_consent_at=timezone.now(),
        completed_at=timezone.now(),
        passed=True,
    )
    InterviewRecording.objects.create(
        company=company,
        interview=round1,
        file_path=f"tenants/{company.id}/interviews/{round1.id}/rec.webm",
        content_type="audio/webm",
        size_bytes=4096,
        duration_seconds=120,
        storage_mode="mock",
        consent_verified=True,
    )
    InterviewTranscript.objects.create(
        company=company,
        interview=round1,
        turns_json=[{"q": "Explain DRF optimization", "a": "Use select_related and indexes."}],
        full_transcript_text="Candidate clearly explained MySQL 8 indexing and DRF optimization.",
    )
    InterviewScorecard.objects.create(
        company=company,
        interview=round1,
        technical_score=82.0,
        problem_solving_score=78.0,
        practical_score=80.0,
        communication_score=85.0,
        confidence_score=80.0,
        weighted_total_score=80.6,
        passed=True,
        strengths_json=["Clear system design tradeoffs", "Strong SQL indexing knowledge"],
        weak_areas_json=["Minor latency metric ambiguity"],
        evidence_json=[{"turn": 1, "note": "Accurate answer on MySQL composite indexes"}],
        summary_reason="Solid Round 1 performance.",
        model_version="mock-gpt4o-mini-2026-v1",
    )

    asmt = RoleAssessment.objects.filter(company=company).first()
    if asmt is None:
        asmt = RoleAssessment.objects.create(
            company=company,
            created_by=recruiter,
            job=job,
            title="Python Backend Round 2",
            role_track=RoleTrack.PYTHON,
        )
    AssessmentAttempt.objects.create(
        company=company,
        application=app,
        candidate=app.candidate,
        job=job,
        assessment=asmt,
        invited_by=recruiter,
        status=R2AttemptStatus.SUBMITTED,
        total_score=86.0,
        passed=True,
        ai_evaluation_summary="Passed all coding and debugging test cases cleanly.",
    )
    return app


def test_client_job_request_conversion_and_approval(client, phase8_tenants):
    comp_a = phase8_tenants["company_a"]
    comp_b = phase8_tenants["company_b"]
    pwd = phase8_tenants["password"]

    client_a = _login_client_otp(client, comp_a.slug, "client@acme.example.test")
    client_b = _login_client_otp(client, comp_b.slug, "client@horizon.example.test")
    recruiter_a = _login_staff(client, "recruiter@acme.example.test", pwd)

    # Client raises a job requisition request
    req_resp = client.post(
        "/api/v1/client/job-requests/",
        data=json.dumps(
            {
                "title": "Agency Staff Principal API Architect (Synthetic)",
                "department": "Platform Engineering",
                "description": "Design resilient multi-tenant REST APIs in Django and MySQL 8.",
                "skills_json": ["Python", "Django", "MySQL 8"],
                "min_experience_years": 5,
                "max_experience_years": 9,
                "salary_min_inr": 2000000,
                "salary_max_inr": 3200000,
                "location": "Bengaluru / Hybrid",
                "openings_count": 1,
            }
        ),
        content_type="application/json",
        **_auth_headers(client_a["access"]),
    )
    assert req_resp.status_code == 201, req_resp.content
    req_id = req_resp.json()["id"]

    # Client cannot invoke staff conversion route
    client_conv_deny = client.post(
        f"/api/v1/hiring/job-requests/{req_id}/convert/",
        data=json.dumps({}),
        content_type="application/json",
        **_auth_headers(client_a["access"]),
    )
    assert client_conv_deny.status_code == 403

    # Company B client cannot see Company A request
    list_b = client.get("/api/v1/client/job-requests/", **_auth_headers(client_b["access"]))
    assert list_b.status_code == 200
    assert all(item["id"] != req_id for item in list_b.json())

    # Recruiter lists requests and converts into an agency Job pending approval
    staff_reqs = client.get(
        "/api/v1/hiring/job-requests/", **_auth_headers(recruiter_a["access"])
    )
    assert staff_reqs.status_code == 200
    assert any(r["id"] == req_id for r in staff_reqs.json())

    conv_resp = client.post(
        f"/api/v1/hiring/job-requests/{req_id}/convert/",
        data=json.dumps({"blind_screening_enabled": True}),
        content_type="application/json",
        **_auth_headers(recruiter_a["access"]),
    )
    assert conv_resp.status_code == 200, conv_resp.content
    job_data = conv_resp.json()["job"]
    assert job_data["is_agency_job"] is True
    assert job_data["status"] == JobStatus.PENDING_APPROVAL

    # Client sees agency job in /api/v1/client/jobs/ and approves it to Open
    client_jobs = client.get("/api/v1/client/jobs/", **_auth_headers(client_a["access"]))
    assert client_jobs.status_code == 200
    assert any(j["id"] == job_data["id"] for j in client_jobs.json())

    approve_resp = client.post(
        f"/api/v1/client/jobs/{job_data['id']}/approve/",
        data=json.dumps({"reason": "Approved compensation and round plan"}),
        content_type="application/json",
        **_auth_headers(client_a["access"]),
    )
    assert approve_resp.status_code == 200, approve_resp.content
    assert approve_resp.json()["status"] == JobStatus.OPEN


def test_explicit_candidate_sharing_isolation_and_recording_gate(client, phase8_tenants):
    comp_a = phase8_tenants["company_a"]
    comp_b = phase8_tenants["company_b"]
    pwd = phase8_tenants["password"]

    job_a = Job.objects.filter(company=comp_a, status=JobStatus.OPEN).first()
    assert job_a is not None
    app_shared = _seed_multi_round_application(
        company=comp_a,
        job=job_a,
        email="shared.candidate.a@example.test",
        name="Kavya Synth (Shared)",
        phone="+919000080101",
    )
    app_private = _seed_multi_round_application(
        company=comp_a,
        job=job_a,
        email="unshared.candidate.a@example.test",
        name="Rohan Synth (Unshared)",
        phone="+919000080102",
    )

    recruiter_a = _login_staff(client, "recruiter@acme.example.test", pwd)
    client_a = _login_client_otp(client, comp_a.slug, "client@acme.example.test")
    client_b = _login_client_otp(client, comp_b.slug, "client@horizon.example.test")

    # Recruiter shares ONLY app_shared with default allow_recording_access=False
    client_org = ClientOrganization.objects.filter(company=comp_a).first()
    share_resp = client.post(
        "/api/v1/hiring/shared-candidates/",
        data=json.dumps(
            {
                "application_id": str(app_shared.id),
                "client_id": str(client_org.id) if client_org else None,
                "share_note": "Top backend shortlist for client review.",
                "allow_recording_access": False,
            }
        ),
        content_type="application/json",
        **_auth_headers(recruiter_a["access"]),
    )
    assert share_resp.status_code == 201, share_resp.content
    share_id = share_resp.json()["id"]
    assert share_resp.json()["allow_recording_access"] is False

    # Client A sees ONLY shared candidate, NEVER unshared app_private
    client_shares = client.get(
        "/api/v1/client/shared-candidates/", **_auth_headers(client_a["access"])
    )
    assert client_shares.status_code == 200
    ids = {row["application_id"] for row in client_shares.json()}
    assert str(app_shared.id) in ids
    assert str(app_private.id) not in ids

    # Unshared lookup or cross-company Client B lookup returns 404
    unshared_404 = client.get(
        f"/api/v1/client/shared-candidates/{app_private.id}/",
        **_auth_headers(client_a["access"]),
    )
    assert unshared_404.status_code == 404

    cross_404 = client.get(
        f"/api/v1/client/shared-candidates/{share_id}/",
        **_auth_headers(client_b["access"]),
    )
    assert cross_404.status_code == 404

    # Detail view hides recordings & transcripts when allow_recording_access=False
    detail_denied = client.get(
        f"/api/v1/client/shared-candidates/{share_id}/",
        **_auth_headers(client_a["access"]),
    )
    assert detail_denied.status_code == 200
    r1_block = detail_denied.json()["history"]["round1"]
    assert r1_block["recording_available"] is True
    assert "recordings" not in r1_block
    assert "transcript_excerpt" not in r1_block

    # Recording endpoint enforces 403 + AuditLog by default (Q-003)
    rec_denied = client.get(
        f"/api/v1/client/shared-candidates/{share_id}/recording/",
        **_auth_headers(client_a["access"]),
    )
    assert rec_denied.status_code == 403
    assert AuditLog.objects.filter(
        company=comp_a, action="client.recording_access_denied", target_id=share_id
    ).exists()

    # Recruiter grants recording permission via PATCH
    patch_resp = client.patch(
        f"/api/v1/hiring/shared-candidates/{share_id}/",
        data=json.dumps({"allow_recording_access": True}),
        content_type="application/json",
        **_auth_headers(recruiter_a["access"]),
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["allow_recording_access"] is True

    rec_ok = client.get(
        f"/api/v1/client/shared-candidates/{share_id}/recording/",
        **_auth_headers(client_a["access"]),
    )
    assert rec_ok.status_code == 200
    assert len(rec_ok.json()["recordings"]) == 1
    assert "MySQL 8 indexing" in rec_ok.json()["recordings"][0]["transcript_excerpt"]
    assert AuditLog.objects.filter(
        company=comp_a, action="client.recording_viewed", target_id=share_id
    ).exists()

    # Reject without written comment fails validation (400)
    bad_reject = client.post(
        f"/api/v1/client/shared-candidates/{share_id}/decision/",
        data=json.dumps({"action": "rejected", "comment": "   "}),
        content_type="application/json",
        **_auth_headers(client_a["access"]),
    )
    assert bad_reject.status_code == 400

    # Approve for HR interview succeeds and updates application status to client_approved
    approve_resp = client.post(
        f"/api/v1/client/shared-candidates/{share_id}/decision/",
        data=json.dumps(
            {
                "action": "approved",
                "comment": "Approved by client hiring director for final HR interview.",
            }
        ),
        content_type="application/json",
        **_auth_headers(client_a["access"]),
    )
    assert approve_resp.status_code == 200, approve_resp.content
    assert approve_resp.json()["share"]["status"] == "approved"
    app_shared.refresh_from_db()
    assert app_shared.status == ApplicationStatus.CLIENT_APPROVED


def test_hire_confidence_report_hr_schedule_and_mandatory_reason_decision(client, phase8_tenants):
    comp_a = phase8_tenants["company_a"]
    pwd = phase8_tenants["password"]
    job_a = Job.objects.filter(company=comp_a, status=JobStatus.OPEN).first()
    app = _seed_multi_round_application(
        company=comp_a,
        job=job_a,
        email="hr.final.candidate@example.test",
        name="Meera Synth (HR Final)",
        phone="+919000080103",
    )

    admin_a = _login_staff(client, "admin@acme.example.test", pwd)
    hr_a = _login_staff(client, "hrmanager@acme.example.test", pwd)
    recruiter_a = _login_staff(client, "recruiter@acme.example.test", pwd)
    interviewer_a = _login_staff(client, "interviewer@acme.example.test", pwd)
    mgmt_a = _login_staff(client, "management@acme.example.test", pwd)
    client_a = _login_client_otp(client, comp_a.slug, "client@acme.example.test")

    # Generate Hire Confidence report via Shared AI Service
    hc_resp = client.post(
        f"/api/v1/hiring/applications/{app.id}/hire-confidence/",
        data=json.dumps({}),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    assert hc_resp.status_code == 201, hc_resp.content
    hc_data = hc_resp.json()
    assert hc_data["confidence_score"] > 70.0
    assert hc_data["evidence_json"]["protected_attributes_stripped"] is True
    assert HireConfidenceReport.objects.filter(company=comp_a, application=app).exists()
    assert AIEvaluation.objects.filter(
        company=comp_a, module="hr_decision", target_id=str(app.id)
    ).exists()

    # Schedule HR Interview with Teams link (also verify Meet provider option works)
    start_iso = (timezone.now() + timedelta(days=2)).replace(microsecond=0).isoformat()
    sched_resp = client.post(
        "/api/v1/hiring/hr-interviews/",
        data=json.dumps(
            {
                "application_id": str(app.id),
                "scheduled_start_at": start_iso,
                "duration_minutes": 30,
                "meeting_provider": "microsoft_teams",
            }
        ),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    assert sched_resp.status_code == 201, sched_resp.content
    hr_iv_data = sched_resp.json()
    assert hr_iv_data["meeting_link"].startswith("https://teams.microsoft.com/l/meetup-join/")
    assert hr_iv_data["calendar_sync_mode"] == "mock"
    app.refresh_from_db()
    assert app.status == ApplicationStatus.HR_INTERVIEW

    # RBAC check: ONLY HR Manager (interviews.approve) can save final HR decision
    for non_approver in (recruiter_a, admin_a, interviewer_a, mgmt_a, client_a):
        deny = client.post(
            f"/api/v1/hiring/applications/{app.id}/decision/",
            data=json.dumps(
                {
                    "decision": "selected",
                    "feedback_notes": "Attempt without interviews.approve",
                    "decision_reason": "Should fail with 403",
                }
            ),
            content_type="application/json",
            **_auth_headers(non_approver["access"]),
        )
        assert deny.status_code == 403

    # Mandatory validation: missing feedback_notes -> 400
    missing_fb = client.post(
        f"/api/v1/hiring/applications/{app.id}/decision/",
        data=json.dumps(
            {
                "decision": "selected",
                "feedback_notes": "   ",
                "decision_reason": "Strong candidate",
            }
        ),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    assert missing_fb.status_code == 400

    # Mandatory validation: missing decision_reason -> 400
    missing_reason = client.post(
        f"/api/v1/hiring/applications/{app.id}/decision/",
        data=json.dumps(
            {
                "decision": "on_hold",
                "feedback_notes": "Good communication skills.",
                "decision_reason": "",
            }
        ),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    assert missing_reason.status_code == 400

    # HR Manager saves valid Selected decision with feedback & reason
    save_ok = client.post(
        f"/api/v1/hiring/applications/{app.id}/decision/",
        data=json.dumps(
            {
                "decision": "selected",
                "feedback_notes": "Demonstrated ownership and strong cultural alignment.",
                "decision_reason": "Cleared all 4 rounds (82%+ avg) and aligned within budget.",
                "communication_rating": 5,
                "culture_fit_rating": 5,
                "compensation_alignment": "Aligned to 22 LPA INR CTC band",
                "hr_interview_id": hr_iv_data["id"],
            }
        ),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    assert save_ok.status_code == 200, save_ok.content
    assert save_ok.json()["application_status"] == ApplicationStatus.SELECTED
    assert save_ok.json()["hr_interview"]["final_decision"] == "selected"

    # Candidate timeline records HR decision & Hire Confidence events
    timeline_resp = client.get(
        f"/api/v1/candidates/{app.candidate_id}/timeline/",
        **_auth_headers(hr_a["access"]),
    )
    assert timeline_resp.status_code == 200
    event_types = {ev["event_type"] for ev in timeline_resp.json()["events"]}
    assert "hire_confidence_generated" in event_types
    assert "hr_interview_scheduled" in event_types
    assert "hr_decision_saved" in event_types


def test_cross_tenant_isolation_assigned_scope_and_celery_tasks(client, phase8_tenants):
    comp_a = phase8_tenants["company_a"]
    comp_b = phase8_tenants["company_b"]
    pwd = phase8_tenants["password"]
    job_a = Job.objects.filter(company=comp_a, status=JobStatus.OPEN).first()

    app_assigned = _seed_multi_round_application(
        company=comp_a,
        job=job_a,
        email="assigned.hr@example.test",
        name="Dev Synth (Assigned)",
        phone="+919000080104",
    )
    app_unassigned = _seed_multi_round_application(
        company=comp_a,
        job=job_a,
        email="unassigned.hr@example.test",
        name="Neha Synth (Unassigned)",
        phone="+919000080105",
    )

    hr_a = _login_staff(client, "hrmanager@acme.example.test", pwd)
    admin_b = _login_staff(client, "admin@horizon.example.test", pwd)
    interviewer_a = _login_staff(client, "interviewer@acme.example.test", pwd)
    mgmt_a = _login_staff(client, "management@acme.example.test", pwd)

    interviewer_user = User.objects.get(company=comp_a, email="interviewer@acme.example.test")
    start_iso = (timezone.now() + timedelta(days=3)).replace(microsecond=0).isoformat()
    sched = client.post(
        "/api/v1/hiring/hr-interviews/",
        data=json.dumps(
            {
                "application_id": str(app_assigned.id),
                "scheduled_start_at": start_iso,
                "meeting_provider": "google_meet",
                "hr_reviewer_id": str(interviewer_user.id),
            }
        ),
        content_type="application/json",
        **_auth_headers(hr_a["access"]),
    )
    assert sched.status_code == 201
    assert sched.json()["meeting_link"].startswith("https://meet.google.com/hr-")
    hr_iv_id = sched.json()["id"]

    # Company B Staff cannot access Company A hiring endpoints (404 / 403)
    assert (
        client.get(
            f"/api/v1/hiring/applications/{app_assigned.id}/history/",
            **_auth_headers(admin_b["access"]),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/hiring/applications/{app_assigned.id}/hire-confidence/",
            data=json.dumps({}),
            content_type="application/json",
            **_auth_headers(admin_b["access"]),
        ).status_code
        == 404
    )

    # Assigned Interviewer sees app_assigned ONLY and gets 404 on app_unassigned
    assert (
        client.get(
            f"/api/v1/hiring/applications/{app_assigned.id}/history/",
            **_auth_headers(interviewer_a["access"]),
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/hiring/applications/{app_unassigned.id}/history/",
            **_auth_headers(interviewer_a["access"]),
        ).status_code
        == 404
    )

    # Management has read-only access (200 GET, 403 POST)
    assert (
        client.get(
            f"/api/v1/hiring/applications/{app_assigned.id}/history/",
            **_auth_headers(mgmt_a["access"]),
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/hiring/applications/{app_assigned.id}/hire-confidence/",
            data=json.dumps({}),
            content_type="application/json",
            **_auth_headers(mgmt_a["access"]),
        ).status_code
        == 403
    )

    # Celery cross-tenant PermissionError guards
    client_org = ClientOrganization.objects.filter(company=comp_a).first()
    share = SharedCandidateRecord.objects.create(
        company=comp_a,
        application=app_assigned,
        candidate=app_assigned.candidate,
        job=job_a,
        client=client_org,
        shared_by=interviewer_user,
    )
    with pytest.raises(PermissionError):
        notify_client_candidate_shared_task(company_id=str(comp_b.id), share_id=str(share.id))
    with pytest.raises(PermissionError):
        notify_hr_interview_scheduled_task(company_id=str(comp_b.id), hr_interview_id=str(hr_iv_id))

    TEST_OUTBOX.clear()
    res = notify_hr_interview_scheduled_task(company_id=str(comp_a.id), hr_interview_id=str(hr_iv_id))  # noqa: E501
    assert res["dispatched_count"] >= 1
