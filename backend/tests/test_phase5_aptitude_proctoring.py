"""Phase 5 M4 tests: Question Bank, Test Builder, Device/Consent Gates, 3-Strike Proctoring & Review."""  # noqa: E501

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone

from apps.accounts.models import ConsentRecord, PortalType, User
from apps.accounts.tokens import issue_portal_tokens
from apps.aptitude.models import (
    AptitudeTest,
    AttemptStatus,
    IntegrityReviewStatus,
    ProctoringViolation,
    Question,
    TestAttempt,
)
from apps.aptitude.tasks import send_aptitude_invite_reminder_task
from apps.core.messaging import TEST_OUTBOX
from apps.jobs.models import Application, ApplicationStatus, Job
from apps.jobs.services import submit_application
from apps.tenants.models import AuditLog, Company, CompanySettings, Notification
from tests.test_phase3_screening_candidates import _login_staff


def _make_png_bytes() -> bytes:
    # Minimal valid PNG header + IHDR chunk bytes sufficient for magic-byte verification
    return b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"  # noqa: E501


def _make_webm_bytes() -> bytes:
    return b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81\x01\x42\xf2\x81\x04\x42\xf3\x81\x08"


@pytest.fixture
def phase5_tenants(db) -> dict[str, Company]:
    call_command("seed_synthetic_data")
    return {
        "acme": Company.objects.get(slug="acme-staffing-synth"),
        "horizon": Company.objects.get(slug="horizon-tech-synth"),
    }


def _create_shortlisted_candidate_app(
    *,
    company: Company,
    job: Job,
    cand_user: User,
) -> Application:
    app = submit_application(
        job=job,
        full_name=cand_user.full_name,
        email=cand_user.email,
        phone=cand_user.get_phone_decrypted() or "+919000000107",
        source_code="career_page",
        consent_accepted=True,
        require_open_job=True,
    )
    app.status = ApplicationStatus.SHORTLISTED
    app.save(update_fields=["status", "updated_at"])
    app.candidate.portal_user = cand_user
    app.candidate.save(update_fields=["portal_user", "updated_at"])
    return app


@pytest.mark.django_db
def test_question_bank_bulk_import_randomized_paper_and_strict_above_50_pass(
    client, phase5_tenants
):
    TEST_OUTBOX.clear()
    acme = phase5_tenants["acme"]
    recruiter = _login_staff(client, "recruiter@acme.example.test")["access"]
    cand_user = User.objects.get(company=acme, email="candidate@acme.example.test")
    cand_token = issue_portal_tokens(cand_user, PortalType.CANDIDATE)["access"]
    job = Job.objects.filter(company=acme, slug="senior-python-engineer-acme").first()
    assert job is not None

    # 1. Create MCQ manually + CSV bulk import (4 marks total -> 50% vs 75% test)
    q_add = client.post(
        "/api/v1/aptitude/questions/",
        data=json.dumps(
            {
                "topic": "Python Core",
                "difficulty": "easy",
                "question_text": "What does PEP 8 standardize?",
                "options_json": ["Code style", "Memory allocation", "MySQL locks", "TLS keys"],
                "correct_option_index": 0,
                "marks": 1,
            }
        ),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {recruiter}",
    )
    assert q_add.status_code == 201, q_add.content

    csv_payload = (
        "topic,difficulty,question_text,options_pipe,correct_index,marks\n"
        "Databases,medium,What index speeds up composite lookups?,B-Tree|FIFO|ROT13|UDP,0,1\n"
        "Security,hard,Which header stops clickjacking?,X-Frame-Options|Host|Accept|ETag,0,1\n"
    )
    # Note: services expects correct_option_index column name
    csv_payload = csv_payload.replace("correct_index", "correct_option_index")
    q_imp = client.post(
        "/api/v1/aptitude/questions/import/",
        data=json.dumps({"csv_text": csv_payload}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {recruiter}",
    )
    assert q_imp.status_code == 201, q_imp.content
    assert len(q_imp.json()) == 2

    # 2. Build 4-question Aptitude Test (2 easy, 1 medium, 1 hard)
    t_resp = client.post(
        "/api/v1/aptitude/tests/",
        data=json.dumps(
            {
                "job_id": str(job.id),
                "title": "Backend Phase 5 Quiz",
                "duration_minutes": 15,
                "pass_mark_percent": 50.0,
                "easy_count": 2,
                "medium_count": 1,
                "hard_count": 1,
                "randomize_questions": True,
                "invite_validity_hours": 48,
            }
        ),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {recruiter}",
    )
    assert t_resp.status_code == 201, t_resp.content
    test_id = t_resp.json()["id"]

    # 3. Invite shortlisted candidate & verify pre-start gate blocks missing consent/devices
    app = _create_shortlisted_candidate_app(company=acme, job=job, cand_user=cand_user)
    inv_resp = client.post(
        f"/api/v1/aptitude/tests/{test_id}/invite/",
        data=json.dumps({"application_id": str(app.id)}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {recruiter}",
    )
    assert inv_resp.status_code == 201, inv_resp.content
    attempt_id = inv_resp.json()["id"]
    app.refresh_from_db()
    assert app.status == ApplicationStatus.APTITUDE_INVITED

    # Question paper hidden before passing pre-test readiness checks
    cand_detail = client.get(
        f"/api/v1/candidate/aptitude/attempts/{attempt_id}/",
        HTTP_AUTHORIZATION=f"Bearer {cand_token}",
    )
    assert cand_detail.status_code == 200
    assert cand_detail.json()["question_paper"] == []

    # Missing screen_share or consent MUST fail (400)
    bad_start = client.post(
        f"/api/v1/candidate/aptitude/attempts/{attempt_id}/start/",
        data=json.dumps(
            {
                "camera_ready": True,
                "microphone_ready": True,
                "screen_share_ready": False,
                "id_photo_checked": True,
                "rules_accepted": True,
                "recording_consent_accepted": True,
            }
        ),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {cand_token}",
    )
    assert bad_start.status_code == 400

    # Valid readiness checks + real PNG ID photo unlocks randomized paper WITHOUT answer keys
    good_start = client.post(
        f"/api/v1/candidate/aptitude/attempts/{attempt_id}/start/",
        data={
            "camera_ready": "true",
            "microphone_ready": "true",
            "screen_share_ready": "true",
            "id_photo_checked": "true",
            "rules_accepted": "true",
            "recording_consent_accepted": "true",
            "id_photo_file": SimpleUploadedFile(
                "id_check.png", _make_png_bytes(), content_type="image/png"
            ),
        },
        HTTP_AUTHORIZATION=f"Bearer {cand_token}",
    )
    assert good_start.status_code == 200, good_start.content
    paper = good_start.json()["question_paper"]
    assert len(paper) == 4
    assert all("correct_option_index" not in q for q in paper)
    assert ConsentRecord.objects.filter(
        company=acme, user=cand_user, consent_type=ConsentRecord.ConsentType.PROCTORING
    ).exists()

    # 4. Answer 3 of 4 correctly (75% > 50%) -> passes cleanly to aptitude_passed!
    q_lookup = {str(q.id): q for q in Question.objects.filter(company=acme)}
    for idx, pq in enumerate(paper):
        q_obj = q_lookup[pq["question_id"]]
        chosen = q_obj.correct_option_index if idx < 3 else (q_obj.correct_option_index + 1) % 4
        ans_r = client.post(
            f"/api/v1/candidate/aptitude/attempts/{attempt_id}/answers/",
            data=json.dumps(
                {
                    "question_id": pq["question_id"],
                    "selected_option_index": chosen,
                    "time_spent_seconds": 18,
                }
            ),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {cand_token}",
        )
        assert ans_r.status_code == 200

    sub_r = client.post(
        f"/api/v1/candidate/aptitude/attempts/{attempt_id}/submit/",
        HTTP_AUTHORIZATION=f"Bearer {cand_token}",
    )
    assert sub_r.status_code == 200, sub_r.content
    sub_data = sub_r.json()
    assert sub_data["score_percentage"] == 75.0
    assert sub_data["correct_count"] == 3
    assert sub_data["wrong_count"] == 1
    assert sub_data["passed"] is True
    assert sub_data["integrity_score"] == 100.0
    app.refresh_from_db()
    assert app.status == ApplicationStatus.APTITUDE_PASSED

    # 5. Verify exact 50.0% score fails strictly ("Above 50%")
    second_cand = User.objects.create_user(
        email="exact50@acme.example.test",
        full_name="Fifty Percent Synth",
        company=acme,
        portal_type=PortalType.CANDIDATE,
        phone="+919000000199",
    )
    app2 = _create_shortlisted_candidate_app(company=acme, job=job, cand_user=second_cand)
    cand2_token = issue_portal_tokens(second_cand, PortalType.CANDIDATE)["access"]
    inv2 = client.post(
        f"/api/v1/aptitude/tests/{test_id}/invite/",
        data=json.dumps({"application_id": str(app2.id)}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {recruiter}",
    ).json()
    start2 = client.post(
        f"/api/v1/candidate/aptitude/attempts/{inv2['id']}/start/",
        data=json.dumps(
            {
                "camera_ready": True,
                "microphone_ready": True,
                "screen_share_ready": True,
                "id_photo_checked": True,
                "rules_accepted": True,
                "recording_consent_accepted": True,
            }
        ),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {cand2_token}",
    ).json()
    for idx, pq in enumerate(start2["question_paper"]):
        q_obj = q_lookup[pq["question_id"]]
        chosen = q_obj.correct_option_index if idx < 2 else (q_obj.correct_option_index + 1) % 4
        client.post(
            f"/api/v1/candidate/aptitude/attempts/{inv2['id']}/answers/",
            data=json.dumps(
                {
                    "question_id": pq["question_id"],
                    "selected_option_index": chosen,
                    "time_spent_seconds": 12,
                }
            ),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {cand2_token}",
        )
    sub2 = client.post(
        f"/api/v1/candidate/aptitude/attempts/{inv2['id']}/submit/",
        HTTP_AUTHORIZATION=f"Bearer {cand2_token}",
    ).json()
    assert sub2["score_percentage"] == 50.0
    assert sub2["passed"] is False
    app2.refresh_from_db()
    assert app2.status == ApplicationStatus.NOT_QUALIFIED


@pytest.mark.django_db
def test_proctoring_3_strike_freeze_eye_gaze_protection_evidence_and_review(
    client, phase5_tenants
):
    acme = phase5_tenants["acme"]
    horizon = phase5_tenants["horizon"]
    recruiter = _login_staff(client, "recruiter@acme.example.test")["access"]
    hr = _login_staff(client, "hrmanager@acme.example.test")["access"]
    interviewer = _login_staff(client, "interviewer@acme.example.test")["access"]
    horizon_admin = _login_staff(client, "admin@horizon.example.test")["access"]
    horizon_recruiter = _login_staff(client, "recruiter@horizon.example.test")["access"]

    cand_user = User.objects.get(company=acme, email="candidate@acme.example.test")
    cand_token = issue_portal_tokens(cand_user, PortalType.CANDIDATE)["access"]
    job = Job.objects.filter(company=acme, slug="senior-python-engineer-acme").first()
    test_obj = AptitudeTest.objects.filter(company=acme, job=job).first()
    assert test_obj is not None
    app = _create_shortlisted_candidate_app(company=acme, job=job, cand_user=cand_user)

    inv = client.post(
        f"/api/v1/aptitude/tests/{test_obj.id}/invite/",
        data=json.dumps({"application_id": str(app.id)}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {recruiter}",
    ).json()
    attempt_id = inv["id"]

    start_res = client.post(
        f"/api/v1/candidate/aptitude/attempts/{attempt_id}/start/",
        data=json.dumps(
            {
                "camera_ready": True,
                "microphone_ready": True,
                "screen_share_ready": True,
                "id_photo_checked": True,
                "rules_accepted": True,
                "recording_consent_accepted": True,
            }
        ),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {cand_token}",
    ).json()

    # Save 4/6 correct answers first (~66.67%) so after Valid clearance candidate passes
    q_lookup = {str(q.id): q for q in Question.objects.filter(company=acme)}
    for idx, pq in enumerate(start_res["question_paper"]):
        q_obj = q_lookup[pq["question_id"]]
        chosen = q_obj.correct_option_index if idx < 4 else (q_obj.correct_option_index + 1) % 4
        client.post(
            f"/api/v1/candidate/aptitude/attempts/{attempt_id}/answers/",
            data=json.dumps({"question_id": pq["question_id"], "selected_option_index": chosen}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {cand_token}",
        )

    # Reject spoofed evidence file magic bytes
    bad_ev = client.post(
        f"/api/v1/candidate/aptitude/attempts/{attempt_id}/violations/",
        data={
            "violation_type": "tab_switch",
            "evidence_type": "screenshot",
            "evidence_file": SimpleUploadedFile("fake.png", b"NOTAPNG", content_type="image/png"),
        },
        HTTP_AUTHORIZATION=f"Bearer {cand_token}",
    )
    assert bad_ev.status_code == 400

    # Strike 1: looking_away (-5 -> 95.0)
    v1 = client.post(
        f"/api/v1/candidate/aptitude/attempts/{attempt_id}/violations/",
        data={
            "violation_type": "looking_away",
            "evidence_type": "screenshot",
            "details": "Eye gaze shifted > 5s",
            "evidence_file": SimpleUploadedFile("s1.png", _make_png_bytes(), content_type="image/png"),  # noqa: E501
        },
        HTTP_AUTHORIZATION=f"Bearer {cand_token}",
    )
    assert v1.status_code == 200
    assert v1.json()["warning_banner"] == "warning_1"
    assert v1.json()["attempt"]["integrity_score"] == 95.0

    # Strike 2: tab_switch (-10 -> 85.0)
    v2 = client.post(
        f"/api/v1/candidate/aptitude/attempts/{attempt_id}/violations/",
        data={
            "violation_type": "tab_switch",
            "evidence_type": "clip_10s",
            "details": "Window visibility hidden",
            "evidence_file": SimpleUploadedFile("c2.webm", _make_webm_bytes(), content_type="video/webm"),  # noqa: E501
        },
        HTTP_AUTHORIZATION=f"Bearer {cand_token}",
    )
    assert v2.status_code == 200
    assert v2.json()["warning_banner"] == "final_warning_2"
    assert v2.json()["attempt"]["integrity_score"] == 85.0

    # Strike 3: multiple_faces (-25 -> 60.0) under default FREEZE policy -> freezes for review
    v3 = client.post(
        f"/api/v1/candidate/aptitude/attempts/{attempt_id}/violations/",
        data={
            "violation_type": "multiple_faces",
            "evidence_type": "screenshot",
            "details": "Two faces visible in camera frame",
            "evidence_file": SimpleUploadedFile("s3.png", _make_png_bytes(), content_type="image/png"),  # noqa: E501
        },
        HTTP_AUTHORIZATION=f"Bearer {cand_token}",
    )
    assert v3.status_code == 200
    assert v3.json()["warning_banner"] == "strike_3_freeze"
    att_v3 = v3.json()["attempt"]
    assert att_v3["status"] == AttemptStatus.FROZEN
    assert att_v3["integrity_score"] == 60.0
    assert att_v3["integrity_review_status"] == IntegrityReviewStatus.PENDING_REVIEW
    assert att_v3["passed"] is False

    app.refresh_from_db()
    assert app.status == ApplicationStatus.UNDER_INTEGRITY_REVIEW
    assert Notification.objects.filter(company=acme, portal_scope=PortalType.STAFF).exists()

    # Subsequent answer write blocked while frozen
    blocked_ans = client.post(
        f"/api/v1/candidate/aptitude/attempts/{attempt_id}/answers/",
        data=json.dumps({"question_id": start_res["question_paper"][0]["question_id"], "selected_option_index": 1}),  # noqa: E501
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {cand_token}",
    )
    assert blocked_ans.status_code == 400

    # Cross-company & RBAC isolation on reports, evidence & reviews
    assert (
        client.get(
            f"/api/v1/proctoring/attempts/{attempt_id}/",
            HTTP_AUTHORIZATION=f"Bearer {horizon_admin}",
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/proctoring/attempts/{attempt_id}/review/",
            data=json.dumps({"decision": "valid", "reason": "Unauthorized tenant"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {horizon_recruiter}",
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/proctoring/attempts/{attempt_id}/review/",
            data=json.dumps({"decision": "valid", "reason": "No permission"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {interviewer}",
        ).status_code
        == 403
    )

    # Signed private evidence retrieval works for Acme recruiter and audits access
    viol_id = att_v3["violations"][1]["id"]
    link_r = client.get(
        f"/api/v1/proctoring/violations/{viol_id}/evidence/?issue_link=true",
        HTTP_AUTHORIZATION=f"Bearer {recruiter}",
    )
    assert link_r.status_code == 200
    ev_dl = client.get(link_r.json()["download_url"], HTTP_AUTHORIZATION=f"Bearer {recruiter}")
    assert ev_dl.status_code == 200
    assert ev_dl.content == _make_webm_bytes()
    assert AuditLog.objects.filter(company=acme, action="proctoring.evidence_viewed").exists()

    # Empty review reason MUST be rejected
    no_reason = client.post(
        f"/api/v1/proctoring/attempts/{attempt_id}/review/",
        data=json.dumps({"decision": "valid", "reason": "   "}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {recruiter}",
    )
    assert no_reason.status_code == 400

    # Recruiter marks Valid with written reason -> clears candidate (66.67% > 50%) to pass
    valid_rev = client.post(
        f"/api/v1/proctoring/attempts/{attempt_id}/review/",
        data=json.dumps(
            {
                "decision": "valid",
                "reason": "Verified room reflection false-positive; technical answers authentic.",
            }
        ),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {recruiter}",
    )
    assert valid_rev.status_code == 200
    assert valid_rev.json()["integrity_review_status"] == IntegrityReviewStatus.CLEARED_VALID
    assert valid_rev.json()["passed"] is True
    app.refresh_from_db()
    assert app.status == ApplicationStatus.APTITUDE_PASSED
    assert AuditLog.objects.filter(company=acme, action="proctoring.attempt_reviewed").exists()

    # Check CompanySettings 'terminate' policy + Eye-Gaze never auto-rejects + Malpractice rejection
    acme_settings = CompanySettings.objects.get(company=acme)
    acme_settings.proctoring_strike_action = CompanySettings.ProctoringStrikeAction.TERMINATE
    acme_settings.save()

    cand_eye = User.objects.create_user(
        email="eyegaze@acme.example.test",
        full_name="Gaze Synth",
        company=acme,
        portal_type=PortalType.CANDIDATE,
        phone="+919000000188",
    )
    app_eye = _create_shortlisted_candidate_app(company=acme, job=job, cand_user=cand_eye)
    tok_eye = issue_portal_tokens(cand_eye, PortalType.CANDIDATE)["access"]
    inv_eye = client.post(
        f"/api/v1/aptitude/tests/{test_obj.id}/invite/",
        data=json.dumps({"application_id": str(app_eye.id)}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {hr}",
    ).json()
    client.post(
        f"/api/v1/candidate/aptitude/attempts/{inv_eye['id']}/start/",
        data=json.dumps(
            {
                "camera_ready": True,
                "microphone_ready": True,
                "screen_share_ready": True,
                "id_photo_checked": True,
                "rules_accepted": True,
                "recording_consent_accepted": True,
            }
        ),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {tok_eye}",
    )
    for _ in range(3):
        last_v = client.post(
            f"/api/v1/candidate/aptitude/attempts/{inv_eye['id']}/violations/",
            data=json.dumps({"violation_type": "looking_away", "evidence_type": "screenshot"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {tok_eye}",
        )
    assert last_v.json()["warning_banner"] == "strike_3_terminate"
    assert last_v.json()["attempt"]["status"] == AttemptStatus.TERMINATED
    assert ProctoringViolation.objects.filter(
        attempt_id=inv_eye["id"], is_eye_gaze_only=True
    ).count() == 3
    app_eye.refresh_from_db()
    # NEVER auto-rejected! Must stay under_integrity_review until human decides!
    assert app_eye.status == ApplicationStatus.UNDER_INTEGRITY_REVIEW

    # HR marks malpractice with reason -> moves to rejected
    mal_r = client.post(
        f"/api/v1/proctoring/attempts/{inv_eye['id']}/review/",
        data=json.dumps({"decision": "malpractice", "reason": "Confirmed secondary reference screen."}),  # noqa: E501
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {hr}",
    )
    assert mal_r.status_code == 200
    app_eye.refresh_from_db()
    assert app_eye.status == ApplicationStatus.REJECTED

    # Timeline & Celery cross-tenant check & expired invite test
    tl_r = client.get(
        f"/api/v1/candidates/{app.candidate_id}/timeline/",
        HTTP_AUTHORIZATION=f"Bearer {recruiter}",
    )
    assert tl_r.status_code == 200
    assert any(e["event_type"] == "proctoring_review" for e in tl_r.json()["events"])

    with pytest.raises(PermissionError, match="Cross-tenant"):
        send_aptitude_invite_reminder_task(company_id=str(horizon.id), attempt_id=str(attempt_id))

    # Candidate expired invite rejected cleanly
    att_exp = TestAttempt.objects.create(
        company=acme,
        test=test_obj,
        application=app_eye,
        candidate=app_eye.candidate,
        invite_token="expired-token-p5",
        invite_expires_at=timezone.now() - timedelta(hours=1),
        status=AttemptStatus.INVITED,
    )
    exp_res = client.post(
        f"/api/v1/candidate/aptitude/attempts/{att_exp.id}/start/",
        data=json.dumps(
            {
                "camera_ready": True,
                "microphone_ready": True,
                "screen_share_ready": True,
                "id_photo_checked": True,
                "rules_accepted": True,
                "recording_consent_accepted": True,
            }
        ),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {tok_eye}",
    )
    assert exp_res.status_code == 400
