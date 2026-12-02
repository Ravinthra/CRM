"""Business services for M7 Client Portal, Sharing, Hire Confidence & HR Decisions."""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import PortalType, User
from apps.ai_gateway.service import get_ai_gateway
from apps.aptitude.models import TestAttempt
from apps.assessments.models import AssessmentAttempt
from apps.candidates.models import ScreeningResult
from apps.hiring.adapters import sync_hr_meeting_to_calendar
from apps.hiring.models import (
    ClientFeedback,
    ClientJobRequest,
    ClientOrganization,
    ClientUser,
    HireConfidenceReport,
    HRFeedback,
    HRInterview,
    SharedCandidateRecord,
)
from apps.hiring.tasks import (
    notify_client_candidate_shared_task,
    notify_hr_interview_scheduled_task,
)
from apps.interviews.models import Interview, InterviewRecording
from apps.jobs.models import Application, ApplicationStatus, Job, JobRoundType, JobStatus
from apps.jobs.services import create_job_with_rounds, transition_application_status
from apps.tenants.models import Company, Notification
from apps.tenants.services import record_audit_event


def ensure_default_client_org_for_company(
    company: Company,
    *,
    preferred_user: User | None = None,
) -> ClientOrganization:
    """Return the ClientUser's ClientOrganization or default company client organization."""
    if preferred_user is not None:
        membership = (
            ClientUser.objects.select_related("client")
            .filter(company=company, user=preferred_user)
            .first()
        )
        if membership is not None:
            return membership.client

    existing = ClientOrganization.objects.filter(company=company, is_active=True).order_by("created_at").first()  # noqa: E501
    if existing is None:
        existing, _ = ClientOrganization.objects.get_or_create(
            company=company,
            name="Enterprise Agency Client",
            defaults={
                "contact_email": preferred_user.email if preferred_user else "",
                "industry": "Technology & Staffing",
                "allow_recording_access": False,
            },
        )
    if preferred_user is not None and preferred_user.portal_type == PortalType.CLIENT:
        ClientUser.objects.get_or_create(
            company=company,
            client=existing,
            user=preferred_user,
            defaults={"title": "Hiring Stakeholder"},
        )
    return existing


@transaction.atomic
def create_client_job_request(
    *,
    company: Company,
    requested_by: User,
    title: str,
    department: str = "Engineering",
    description: str,
    skills: list[str] | None = None,
    min_experience_years: int = 1,
    max_experience_years: int = 5,
    salary_min_inr: int = 600000,
    salary_max_inr: int = 1800000,
    location: str = "Bengaluru, India",
    openings_count: int = 1,
    client_id=None,
    request=None,
) -> ClientJobRequest:
    """Create a Client Portal job requisition request for agency recruiter conversion."""
    if max_experience_years < min_experience_years:
        raise DjangoValidationError("Maximum experience years cannot be less than minimum years.")
    if salary_max_inr < salary_min_inr:
        raise DjangoValidationError("Maximum annual INR CTC cannot be less than minimum CTC.")

    client = None
    if client_id:
        client = ClientOrganization.objects.filter(id=client_id, company=company).first()
        if client is None:
            raise DjangoValidationError("Selected client organization does not belong to this company.")  # noqa: E501
    if client is None:
        client = ensure_default_client_org_for_company(company, preferred_user=requested_by)

    job_req = ClientJobRequest(
        company=company,
        client=client,
        requested_by=requested_by,
        title=title.strip(),
        department=department.strip() or "Engineering",
        description=description.strip(),
        skills_json=[str(s).strip() for s in (skills or []) if str(s).strip()],
        min_experience_years=min_experience_years,
        max_experience_years=max_experience_years,
        salary_min_inr=salary_min_inr,
        salary_max_inr=salary_max_inr,
        location=location.strip() or "Bengaluru, India",
        openings_count=openings_count,
    )
    job_req.full_clean()
    job_req.save()

    Notification.objects.create(
        company=company,
        portal_scope=PortalType.STAFF,
        title=f"New Client Job Request: {job_req.title}",
        message=f"{client.name} requested '{job_req.title}' ({job_req.openings_count} openings).",
    )
    record_audit_event(
        company=company,
        actor_user=requested_by,
        action="client.job_request_created",
        module="hiring",
        target_type="ClientJobRequest",
        target_id=str(job_req.id),
        metadata={"title": job_req.title, "client_id": str(client.id)},
        request=request,
    )
    return job_req


@transaction.atomic
def convert_client_job_request_to_job(
    *,
    job_request: ClientJobRequest,
    actor: User,
    blind_screening_enabled: bool = False,
    request=None,
) -> tuple[ClientJobRequest, Job]:
    """Convert a submitted ClientJobRequest into an agency Job pending client approval."""
    if job_request.company_id != actor.company_id:
        raise DjangoValidationError("Cross-company job request conversion is prohibited.")
    if job_request.status != ClientJobRequest.RequestStatus.SUBMITTED:
        raise DjangoValidationError("Only submitted client job requests can be converted.")

    rounds_data = [
        {
            "round_number": 1,
            "round_type": JobRoundType.SCREENING,
            "name": "AI Resume Screening",
            "pass_mark": 60,
            "duration_minutes": 0,
        },
        {
            "round_number": 2,
            "round_type": JobRoundType.APTITUDE,
            "name": "Proctored Aptitude Test",
            "pass_mark": 51,
            "duration_minutes": 45,
        },
        {
            "round_number": 3,
            "round_type": JobRoundType.AI_ROUND_1,
            "name": "AI Technical Interview (Round 1)",
            "pass_mark": 60,
            "duration_minutes": 25,
        },
        {
            "round_number": 4,
            "round_type": JobRoundType.ROUND_2_PRACTICAL,
            "name": "Coding & Practical (Round 2)",
            "pass_mark": 60,
            "duration_minutes": 60,
        },
        {
            "round_number": 5,
            "round_type": JobRoundType.CLIENT_REVIEW,
            "name": "Client Shortlist Review",
            "pass_mark": 60,
            "duration_minutes": 30,
        },
        {
            "round_number": 6,
            "round_type": JobRoundType.HR_INTERVIEW,
            "name": "HR Interview & Selection",
            "pass_mark": 60,
            "duration_minutes": 30,
        },
    ]
    job = create_job_with_rounds(
        company=job_request.company,
        created_by=actor,
        validated_data={
            "title": job_request.title,
            "department": job_request.department,
            "description": job_request.description,
            "skills_json": list(job_request.skills_json or []),
            "min_experience_years": job_request.min_experience_years,
            "max_experience_years": job_request.max_experience_years,
            "salary_min_inr": job_request.salary_min_inr,
            "salary_max_inr": job_request.salary_max_inr,
            "location": job_request.location,
            "openings_count": job_request.openings_count,
            "is_agency_job": True,
            "blind_screening_enabled": blind_screening_enabled,
            "status": JobStatus.PENDING_APPROVAL,
        },
        rounds_data=rounds_data,
        request=request,
    )
    job_request.status = ClientJobRequest.RequestStatus.CONVERTED
    job_request.converted_job = job
    job_request.converted_by = actor
    job_request.converted_at = timezone.now()
    job_request.save(
        update_fields=["status", "converted_job", "converted_by", "converted_at", "updated_at"]
    )
    record_audit_event(
        company=job_request.company,
        actor_user=actor,
        action="client.job_request_converted",
        module="hiring",
        target_type="ClientJobRequest",
        target_id=str(job_request.id),
        metadata={"converted_job_id": str(job.id)},
        request=request,
    )
    return job_request, job


@transaction.atomic
def share_candidate_with_client(
    *,
    company: Company,
    application: Application,
    shared_by: User,
    client_id=None,
    shared_with_user_id=None,
    share_note: str = "",
    allow_recording_access: bool = False,
    request=None,
) -> SharedCandidateRecord:
    """Explicitly share an application with an agency client (recordings default False)."""
    if application.company_id != company.id:
        raise DjangoValidationError("Application does not belong to the active company.")

    client = None
    if client_id:
        client = ClientOrganization.objects.filter(id=client_id, company=company).first()
        if client is None:
            raise DjangoValidationError("Selected client does not belong to this company.")
    if client is None:
        client = ensure_default_client_org_for_company(company)

    shared_with_user = None
    if shared_with_user_id:
        shared_with_user = User.objects.filter(
            id=shared_with_user_id,
            company=company,
            portal_type=PortalType.CLIENT,
            is_active=True,
        ).first()
        if shared_with_user is None:
            raise DjangoValidationError("Selected client user is not active in this company.")
    else:
        membership = (
            ClientUser.objects.select_related("user")
            .filter(company=company, client=client, user__is_active=True)
            .first()
        )
        if membership:
            shared_with_user = membership.user

    share, created = SharedCandidateRecord.objects.get_or_create(
        company=company,
        application=application,
        client=client,
        defaults={
            "candidate": application.candidate,
            "job": application.job,
            "shared_by": shared_by,
            "shared_with_user": shared_with_user,
            "share_note": share_note.strip(),
            "allow_recording_access": bool(allow_recording_access),
            "status": SharedCandidateRecord.ShareStatus.SHARED,
        },
    )
    if not created:
        share.shared_by = shared_by
        if shared_with_user is not None:
            share.shared_with_user = shared_with_user
        if share_note.strip():
            share.share_note = share_note.strip()
        share.allow_recording_access = bool(allow_recording_access)
        share.full_clean()
        share.save()

    if share_note.strip():
        ClientFeedback.objects.create(
            company=company,
            shared_candidate=share,
            author=shared_by,
            action=ClientFeedback.FeedbackAction.COMMENT,
            comment=f"Recruiter note: {share_note.strip()}",
        )

    record_audit_event(
        company=company,
        actor_user=shared_by,
        action="client.candidate_shared",
        module="hiring",
        target_type="Application",
        target_id=str(application.id),
        metadata={
            "share_id": str(share.id),
            "client_id": str(client.id),
            "allow_recording_access": share.allow_recording_access,
        },
        request=request,
    )
    transaction.on_commit(
        lambda: notify_client_candidate_shared_task.delay(
            company_id=str(company.id),
            share_id=str(share.id),
        )
    )
    return share


@transaction.atomic
def update_shared_candidate_access(
    *,
    share: SharedCandidateRecord,
    actor: User,
    allow_recording_access: bool | None = None,
    share_note: str | None = None,
    request=None,
) -> SharedCandidateRecord:
    """Recruiter/HR controls recording visibility & share note on a shared candidate."""
    if share.company_id != actor.company_id:
        raise DjangoValidationError("Cross-company update is prohibited.")

    changed_fields = ["updated_at"]
    if allow_recording_access is not None:
        share.allow_recording_access = bool(allow_recording_access)
        changed_fields.append("allow_recording_access")
    if share_note is not None:
        share.share_note = share_note.strip()
        changed_fields.append("share_note")
    share.save(update_fields=changed_fields)
    record_audit_event(
        company=share.company,
        actor_user=actor,
        action="client.share_access_updated",
        module="hiring",
        target_type="SharedCandidateRecord",
        target_id=str(share.id),
        metadata={"allow_recording_access": share.allow_recording_access},
        request=request,
    )
    return share


@transaction.atomic
def submit_client_candidate_decision(
    *,
    share: SharedCandidateRecord,
    client_user: User,
    action: str,
    comment: str = "",
    request=None,
) -> tuple[SharedCandidateRecord, ClientFeedback]:
    """Process Client Portal comment, shortlist, approval for interview, or rejection."""
    if share.company_id != client_user.company_id:
        raise DjangoValidationError("Cross-company client review is prohibited.")

    cleaned_comment = (comment or "").strip()
    if action == ClientFeedback.FeedbackAction.COMMENT and not cleaned_comment:
        raise DjangoValidationError("A comment is required.")
    if action == ClientFeedback.FeedbackAction.REJECTED and not cleaned_comment:
        raise DjangoValidationError(
            "A written comment/reason is required when rejecting a shared candidate."
        )

    feedback_text = cleaned_comment or f"Client marked candidate as {action}."
    fb = ClientFeedback.objects.create(
        company=share.company,
        shared_candidate=share,
        author=client_user,
        action=action,
        comment=feedback_text,
    )

    now = timezone.now()
    if action == ClientFeedback.FeedbackAction.SHORTLISTED:
        share.status = SharedCandidateRecord.ShareStatus.SHORTLISTED
        share.decision_comment = feedback_text
        share.decided_by = client_user
        share.decided_at = now
        share.save(
            update_fields=[
                "status",
                "decision_comment",
                "decided_by",
                "decided_at",
                "updated_at",
            ]
        )
    elif action == ClientFeedback.FeedbackAction.APPROVED:
        share.status = SharedCandidateRecord.ShareStatus.APPROVED
        share.decision_comment = feedback_text
        share.decided_by = client_user
        share.decided_at = now
        share.save(
            update_fields=[
                "status",
                "decision_comment",
                "decided_by",
                "decided_at",
                "updated_at",
            ]
        )
        app = share.application
        later_statuses = {
            ApplicationStatus.HR_INTERVIEW,
            ApplicationStatus.SELECTED,
            ApplicationStatus.OFFER_SENT,
            ApplicationStatus.OFFER_ACCEPTED,
            ApplicationStatus.JOINED,
        }
        if app.status not in later_statuses:
            transition_application_status(
                application=app,
                to_status=ApplicationStatus.CLIENT_APPROVED,
                actor=client_user,
                reason=f"Client approved for HR interview: {feedback_text}",
                request=request,
            )
    elif action == ClientFeedback.FeedbackAction.REJECTED:
        share.status = SharedCandidateRecord.ShareStatus.REJECTED
        share.decision_comment = feedback_text
        share.decided_by = client_user
        share.decided_at = now
        share.save(
            update_fields=[
                "status",
                "decision_comment",
                "decided_by",
                "decided_at",
                "updated_at",
            ]
        )
        later_statuses = {
            ApplicationStatus.SELECTED,
            ApplicationStatus.OFFER_SENT,
            ApplicationStatus.OFFER_ACCEPTED,
            ApplicationStatus.JOINED,
        }
        if share.application.status not in later_statuses:
            transition_application_status(
                application=share.application,
                to_status=ApplicationStatus.REJECTED,
                actor=client_user,
                reason=f"Client rejected: {feedback_text}",
                request=request,
            )

    record_audit_event(
        company=share.company,
        actor_user=client_user,
        action=f"client.candidate_{action}",
        module="hiring",
        target_type="Application",
        target_id=str(share.application_id),
        reason=feedback_text,
        metadata={"share_id": str(share.id)},
        request=request,
    )
    return share, fb


def build_application_full_history(
    *,
    company: Company,
    application: Application,
    include_recordings: bool = True,
) -> dict:
    """Compile normalized multi-round history for HR Interviewer / permitted Client views."""
    candidate = application.candidate
    screening = (
        ScreeningResult.objects.filter(company=company, application=application).first()
    )
    aptitude = (
        TestAttempt.objects.filter(company=company, application=application)
        .select_related("test")
        .order_by("-created_at")
        .first()
    )
    round1 = (
        Interview.objects.filter(company=company, application=application)
        .select_related("scorecard", "transcript")
        .prefetch_related("recordings")
        .order_by("-created_at")
        .first()
    )
    round2 = (
        AssessmentAttempt.objects.filter(company=company, application=application)
        .select_related("assessment")
        .order_by("-created_at")
        .first()
    )
    client_shares = list(
        SharedCandidateRecord.objects.filter(company=company, application=application)
        .select_related("client", "shared_by")
        .prefetch_related("feedback_entries__author")
    )
    confidence_reports = list(
        HireConfidenceReport.objects.filter(company=company, application=application)
        .select_related("generated_by")
        .order_by("-created_at")[:5]
    )
    hr_interviews = list(
        HRInterview.objects.filter(company=company, application=application)
        .select_related("hr_reviewer", "scheduled_by", "decided_by")
        .order_by("-created_at")
    )
    hr_feedback = list(
        HRFeedback.objects.filter(company=company, application=application)
        .select_related("author")
        .order_by("-created_at")
    )
    status_history = [
        {
            "id": str(h.id),
            "from_status": h.from_status,
            "to_status": h.to_status,
            "reason": h.reason,
            "changed_by_name": h.changed_by.full_name if h.changed_by else "System",
            "created_at": h.created_at.isoformat(),
        }
        for h in application.status_history.select_related("changed_by").all()
    ]

    screening_data = None
    if screening is not None:
        screening_data = {
            "id": str(screening.id),
            "match_score": float(screening.match_score),
            "final_outcome": screening.final_outcome,
            "recommended_outcome": screening.recommended_outcome,
            "matched_skills": screening.matched_skills_json,
            "missing_skills": screening.missing_skills_json,
            "experience_gap_years": float(screening.experience_gap_years),
            "evidence_lines": screening.evidence_lines_json,
            "reason_summary": screening.reason_summary,
            "fake_cv_flagged": screening.fake_cv_flagged,
            "override_reason": screening.override_reason,
        }

    aptitude_data = None
    if aptitude is not None:
        aptitude_data = {
            "id": str(aptitude.id),
            "test_title": aptitude.test.title,
            "status": aptitude.status,
            "score_percentage": float(aptitude.score_percentage),
            "integrity_score": float(aptitude.integrity_score),
            "integrity_review_status": aptitude.integrity_review_status,
            "violation_count": aptitude.violation_count,
            "passed": bool(aptitude.passed),
            "review_decision_reason": aptitude.review_decision_reason,
        }

    round1_data = None
    if round1 is not None:
        sc = getattr(round1, "scorecard", None)
        round1_data = {
            "id": str(round1.id),
            "title": round1.title,
            "status": round1.status,
            "passed": bool(round1.passed),
            "scorecard": (
                {
                    "technical_score": float(sc.technical_score),
                    "problem_solving_score": float(sc.problem_solving_score),
                    "practical_score": float(sc.practical_score),
                    "communication_score": float(sc.communication_score),
                    "confidence_score": float(sc.confidence_score),
                    "weighted_total_score": float(sc.weighted_total_score),
                    "passed": bool(sc.passed),
                    "strengths": sc.strengths_json,
                    "weak_areas": sc.weak_areas_json,
                    "summary_reason": sc.summary_reason,
                }
                if sc
                else None
            ),
            "recording_available": round1.recordings.exists(),
        }
        if include_recordings:
            transcript = getattr(round1, "transcript", None)
            round1_data["transcript_excerpt"] = (
                transcript.full_transcript_text[:1500] if transcript else ""
            )
            round1_data["recordings"] = [
                {
                    "id": str(rec.id),
                    "content_type": rec.content_type,
                    "duration_seconds": rec.duration_seconds,
                    "storage_mode": rec.storage_mode,
                    "consent_verified": rec.consent_verified,
                }
                for rec in round1.recordings.all()
            ]

    round2_data = None
    if round2 is not None:
        round2_data = {
            "id": str(round2.id),
            "assessment_title": round2.assessment.title,
            "role_track": round2.assessment.role_track,
            "status": round2.status,
            "total_score": float(round2.total_score),
            "passed": bool(round2.passed),
            "copy_paste_count": round2.copy_paste_count,
            "tab_switch_count": round2.tab_switch_count,
            "plagiarism_flagged": bool(round2.plagiarism_flagged),
            "max_plagiarism_percent": float(round2.max_plagiarism_percent),
            "ai_evaluation_summary": round2.ai_evaluation_summary,
            "reviewer_notes": round2.reviewer_notes,
        }

    client_review_data = [
        {
            "share_id": str(sh.id),
            "client_name": sh.client.name if sh.client else "Agency Client",
            "status": sh.status,
            "allow_recording_access": sh.allow_recording_access,
            "share_note": sh.share_note,
            "decision_comment": sh.decision_comment,
            "decided_at": sh.decided_at.isoformat() if sh.decided_at else None,
            "feedback_entries": [
                {
                    "id": str(entry.id),
                    "author_name": entry.author.full_name,
                    "action": entry.action,
                    "comment": entry.comment,
                    "created_at": entry.created_at.isoformat(),
                }
                for entry in sh.feedback_entries.all()
            ],
        }
        for sh in client_shares
    ]

    latest_report = confidence_reports[0] if confidence_reports else None
    return {
        "application": {
            "id": str(application.id),
            "status": application.status,
            "applied_at": application.created_at.isoformat(),
            "job_id": str(application.job_id),
            "job_title": application.job.title,
            "job_department": application.job.department,
            "is_agency_job": application.job.is_agency_job,
        },
        "candidate": {
            "id": str(candidate.id),
            "full_name": candidate.full_name,
            "current_role": candidate.current_role,
            "total_experience_years": float(candidate.total_experience_years or 0.0),
            "highest_education": candidate.highest_qualification,
            "current_location": candidate.location,
            "notice_period_days": candidate.notice_period_days,
            "expected_salary_inr": candidate.expected_ctc_inr,
            "skills": list(
                candidate.skills.values_list("name", flat=True)[:20]
            ),
        },
        "screening": screening_data,
        "aptitude": aptitude_data,
        "round1": round1_data,
        "round2": round2_data,
        "client_reviews": client_review_data,
        "latest_hire_confidence_report": (
            {
                "id": str(latest_report.id),
                "confidence_score": float(latest_report.confidence_score),
                "recommendation": latest_report.recommendation,
                "summary": latest_report.summary,
                "stage_scores": latest_report.stage_scores_json,
                "evidence": latest_report.evidence_json,
                "model_version": latest_report.model_version,
                "created_at": latest_report.created_at.isoformat(),
            }
            if latest_report
            else None
        ),
        "hr_interviews": [
            {
                "id": str(iv.id),
                "scheduled_start_at": iv.scheduled_start_at.isoformat(),
                "duration_minutes": iv.duration_minutes,
                "meeting_provider": iv.meeting_provider,
                "meeting_link": iv.meeting_link,
                "calendar_sync_mode": iv.calendar_sync_mode,
                "status": iv.status,
                "final_decision": iv.final_decision,
                "decision_reason": iv.decision_reason,
                "hr_reviewer_name": iv.hr_reviewer.full_name if iv.hr_reviewer else None,
                "decided_by_name": iv.decided_by.full_name if iv.decided_by else None,
                "decided_at": iv.decided_at.isoformat() if iv.decided_at else None,
            }
            for iv in hr_interviews
        ],
        "hr_feedback": [
            {
                "id": str(hf.id),
                "author_name": hf.author.full_name,
                "decision": hf.decision,
                "communication_rating": hf.communication_rating,
                "culture_fit_rating": hf.culture_fit_rating,
                "compensation_alignment": hf.compensation_alignment,
                "feedback_notes": hf.feedback_notes,
                "decision_reason": hf.decision_reason,
                "created_at": hf.created_at.isoformat(),
            }
            for hf in hr_feedback
        ],
        "status_history": status_history,
    }


@transaction.atomic
def generate_application_hire_confidence_report(
    *,
    company: Company,
    application: Application,
    generated_by: User,
    request=None,
) -> HireConfidenceReport:
    """Invoke shared AI Gateway to synthesize Hire Confidence report for an application."""
    if application.company_id != company.id:
        raise DjangoValidationError("Application does not belong to active company.")

    history = build_application_full_history(
        company=company,
        application=application,
        include_recordings=False,
    )
    sc = history["screening"]
    apt = history["aptitude"]
    r1 = history["round1"]
    r1_sc = r1.get("scorecard") if r1 else None
    r2 = history["round2"]
    client_reviews = history["client_reviews"]
    client_status = client_reviews[0]["status"] if client_reviews else ""
    client_comments = [
        entry["comment"]
        for cr in client_reviews
        for entry in cr.get("feedback_entries", [])
    ]

    output = get_ai_gateway().generate_hire_confidence_report(
        company=company,
        application_id=str(application.id),
        job_title=application.job.title,
        pass_mark_percent=60.0,
        candidate_summary=history["candidate"],
        screening_score=sc["match_score"] if sc else None,
        screening_evidence=sc,
        aptitude_score=apt["score_percentage"] if apt else None,
        integrity_score=apt["integrity_score"] if apt else None,
        aptitude_review_status=apt["integrity_review_status"] if apt else "",
        round1_score=r1_sc["weighted_total_score"] if r1_sc else None,
        round1_passed=r1_sc["passed"] if r1_sc else None,
        round1_strengths=r1_sc["strengths"] if r1_sc else [],
        round1_weak_areas=r1_sc["weak_areas"] if r1_sc else [],
        round2_score=r2["total_score"] if r2 else None,
        round2_passed=r2["passed"] if r2 else None,
        plagiarism_flagged=bool(r2["plagiarism_flagged"]) if r2 else False,
        max_plagiarism_percent=float(r2["max_plagiarism_percent"]) if r2 else 0.0,
        client_status=client_status,
        client_comments=client_comments,
    )
    report = HireConfidenceReport.objects.create(
        company=company,
        application=application,
        candidate=application.candidate,
        generated_by=generated_by,
        ai_evaluation=output.ai_evaluation,
        confidence_score=output.confidence_score,
        recommendation=output.recommendation,
        summary=output.summary,
        stage_scores_json=output.stage_scores,
        evidence_json=output.evidence,
        model_version=output.model_version,
    )
    record_audit_event(
        company=company,
        actor_user=generated_by,
        action="hr.hire_confidence_generated",
        module="hiring",
        target_type="Application",
        target_id=str(application.id),
        metadata={
            "report_id": str(report.id),
            "confidence_score": float(report.confidence_score),
        },
        request=request,
    )
    return report


@transaction.atomic
def schedule_hr_interview(
    *,
    company: Company,
    application: Application,
    scheduled_by: User,
    scheduled_start_at,
    duration_minutes: int = 30,
    meeting_provider: str = HRInterview.MeetingProvider.MICROSOFT_TEAMS,
    hr_reviewer_id=None,
    request=None,
) -> HRInterview:
    """Schedule final HR interview with Teams/Meet link and move application to hr_interview."""
    if application.company_id != company.id:
        raise DjangoValidationError("Application does not belong to active company.")

    hr_reviewer = scheduled_by
    if hr_reviewer_id:
        found = User.objects.filter(
            id=hr_reviewer_id,
            company=company,
            portal_type=PortalType.STAFF,
            is_active=True,
        ).first()
        if found is None:
            raise DjangoValidationError("Selected HR reviewer must be an active staff member in this company.")  # noqa: E501
        hr_reviewer = found

    cal = sync_hr_meeting_to_calendar(
        provider=meeting_provider,
        title=f"HR Interview: {application.candidate.full_name} — {application.job.title}",
        start_iso=scheduled_start_at.isoformat(),
    )
    hr_iv = HRInterview(
        company=company,
        application=application,
        candidate=application.candidate,
        job=application.job,
        hr_reviewer=hr_reviewer,
        scheduled_by=scheduled_by,
        scheduled_start_at=scheduled_start_at,
        duration_minutes=duration_minutes,
        meeting_provider=cal.provider,
        meeting_link=cal.meeting_link,
        calendar_event_id=cal.event_id,
        calendar_sync_mode=cal.mode,
    )
    hr_iv.full_clean()
    hr_iv.save()

    if application.status not in {
        ApplicationStatus.SELECTED,
        ApplicationStatus.OFFER_SENT,
        ApplicationStatus.OFFER_ACCEPTED,
        ApplicationStatus.JOINED,
    }:
        transition_application_status(
            application=application,
            to_status=ApplicationStatus.HR_INTERVIEW,
            actor=scheduled_by,
            reason=f"HR interview scheduled ({cal.provider})",
            request=request,
        )

    record_audit_event(
        company=company,
        actor_user=scheduled_by,
        action="hr.interview_scheduled",
        module="hiring",
        target_type="Application",
        target_id=str(application.id),
        metadata={
            "hr_interview_id": str(hr_iv.id),
            "provider": hr_iv.meeting_provider,
            "sync_mode": hr_iv.calendar_sync_mode,
        },
        request=request,
    )
    transaction.on_commit(
        lambda: notify_hr_interview_scheduled_task.delay(
            company_id=str(company.id),
            hr_interview_id=str(hr_iv.id),
        )
    )
    return hr_iv


@transaction.atomic
def record_hr_decision(
    *,
    company: Company,
    application: Application,
    decided_by: User,
    decision: str,
    feedback_notes: str,
    decision_reason: str,
    communication_rating: int = 4,
    culture_fit_rating: int = 4,
    compensation_alignment: str = "",
    hr_interview_id=None,
    request=None,
) -> tuple[HRFeedback, HRInterview | None, Application]:
    """Save mandatory HR feedback + written reason and finalize Selected/Rejected/On hold."""
    if application.company_id != company.id:
        raise DjangoValidationError("Application does not belong to active company.")

    allowed_decisions = {
        HRInterview.DecisionStatus.SELECTED,
        HRInterview.DecisionStatus.REJECTED,
        HRInterview.DecisionStatus.ON_HOLD,
    }
    if decision not in allowed_decisions:
        raise DjangoValidationError(
            "Decision must be 'selected', 'rejected', or 'on_hold'."
        )

    clean_notes = (feedback_notes or "").strip()
    clean_reason = (decision_reason or "").strip()
    if not clean_notes:
        raise DjangoValidationError(
            "HR interview feedback notes are mandatory before saving a decision."
        )
    if not clean_reason:
        raise DjangoValidationError(
            "A written decision reason is mandatory before saving Selected, Rejected, or On hold."
        )

    hr_interview = None
    if hr_interview_id:
        hr_interview = HRInterview.objects.filter(
            id=hr_interview_id,
            company=company,
            application=application,
        ).first()
    if hr_interview is None:
        hr_interview = HRInterview.objects.filter(
            company=company,
            application=application,
        ).order_by("-created_at").first()

    if hr_interview is not None:
        hr_interview.status = HRInterview.ScheduleStatus.COMPLETED
        hr_interview.final_decision = decision
        hr_interview.decision_reason = clean_reason
        hr_interview.decided_by = decided_by
        hr_interview.decided_at = timezone.now()
        hr_interview.save(
            update_fields=[
                "status",
                "final_decision",
                "decision_reason",
                "decided_by",
                "decided_at",
                "updated_at",
            ]
        )

    fb = HRFeedback(
        company=company,
        hr_interview=hr_interview,
        application=application,
        author=decided_by,
        decision=decision,
        communication_rating=max(1, min(5, int(communication_rating))),
        culture_fit_rating=max(1, min(5, int(culture_fit_rating))),
        compensation_alignment=compensation_alignment.strip(),
        feedback_notes=clean_notes,
        decision_reason=clean_reason,
    )
    fb.full_clean()
    fb.save()

    status_map = {
        HRInterview.DecisionStatus.SELECTED: ApplicationStatus.SELECTED,
        HRInterview.DecisionStatus.REJECTED: ApplicationStatus.REJECTED,
        HRInterview.DecisionStatus.ON_HOLD: ApplicationStatus.ON_HOLD,
    }
    updated_app = transition_application_status(
        application=application,
        to_status=status_map[decision],
        actor=decided_by,
        reason=clean_reason,
        request=request,
    )

    record_audit_event(
        company=company,
        actor_user=decided_by,
        action=f"hr.decision_{decision}",
        module="hiring",
        target_type="Application",
        target_id=str(application.id),
        reason=clean_reason,
        metadata={
            "hr_feedback_id": str(fb.id),
            "hr_interview_id": str(hr_interview.id) if hr_interview else None,
            "new_application_status": updated_app.status,
        },
        request=request,
    )
    return fb, hr_interview, updated_app


def get_client_permitted_recording_payload(
    *,
    share: SharedCandidateRecord,
    client_user: User,
    request=None,
) -> tuple[bool, dict]:
    """Return recording/transcript payload ONLY when share.allow_recording_access is enabled."""
    if not share.allow_recording_access:
        record_audit_event(
            company=share.company,
            actor_user=client_user,
            action="client.recording_access_denied",
            module="hiring",
            target_type="SharedCandidateRecord",
            target_id=str(share.id),
            reason="Recording access not permitted by agency recruiter.",
            request=request,
        )
        return False, {
            "detail": "Interview recording & transcript access has not been permitted for this shared candidate."  # noqa: E501
        }

    recordings = list(
        InterviewRecording.objects.filter(
            company=share.company,
            interview__application=share.application,
        ).select_related("interview__transcript")
    )
    record_audit_event(
        company=share.company,
        actor_user=client_user,
        action="client.recording_viewed",
        module="hiring",
        target_type="SharedCandidateRecord",
        target_id=str(share.id),
        metadata={"recordings_count": len(recordings)},
        request=request,
    )
    items = [
        {
            "recording_id": str(r.id),
            "interview_title": r.interview.title,
            "content_type": r.content_type,
            "duration_seconds": r.duration_seconds,
            "storage_mode": r.storage_mode,
            "consent_verified": r.consent_verified,
            "transcript_excerpt": (
                r.interview.transcript.full_transcript_text[:2000]
                if getattr(r.interview, "transcript", None)
                else ""
            ),
        }
        for r in recordings
    ]
    return True, {"share_id": str(share.id), "recordings": items}
