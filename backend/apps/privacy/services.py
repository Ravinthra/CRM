"""DPDP Act 2023 recording retention purge, candidate data export & erasure services."""

from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import ConsentRecord, User
from apps.aptitude.models import ProctoringViolation, TestAttempt
from apps.assessments.models import AssessmentAttempt
from apps.candidates.models import Candidate, CandidateSkill, ScreeningResult
from apps.core.storage import delete_tenant_private_bytes
from apps.interviews.models import Interview, InterviewRecording, InterviewTranscript
from apps.jobs.models import Application, ApplicationStatus, ApplicationStatusHistory
from apps.offers.models import OfferLetter, OnboardingDocument, OnboardingRecord
from apps.privacy.models import CandidateDeletionRequest, RetentionRunLog
from apps.tenants.models import Company
from apps.tenants.services import record_audit_event


def _safe_delete_file(*, company_id: str, rel_path: str) -> bool:
    if not rel_path:
        return False
    try:
        return delete_tenant_private_bytes(company_id=company_id, relative_path=rel_path)
    except (PermissionError, OSError):
        return False


@transaction.atomic
def purge_expired_company_media(
    *,
    company: Company,
    triggered_by: User | None = None,
    as_of=None,
    request=None,
) -> RetentionRunLog:
    """Purge aged interview recordings, proctoring clips & ID photos while retaining scores."""
    retention_days = int(
        getattr(getattr(company, "settings", None), "recording_retention_days", 90) or 90
    )
    now = as_of or timezone.now()
    cutoff = now - timedelta(days=retention_days)
    company_id_str = str(company.id)

    recordings_purged = 0
    clips_purged = 0
    id_photos_purged = 0
    bytes_freed = 0

    expired_recs = InterviewRecording.objects.filter(
        company=company,
        created_at__lt=cutoff,
    ).exclude(file_path="")
    for rec in expired_recs:
        _safe_delete_file(company_id=company_id_str, rel_path=rec.file_path)
        bytes_freed += int(rec.size_bytes or 0)
        rec.file_path = ""
        rec.save(update_fields=["file_path", "updated_at"])
        recordings_purged += 1

    expired_clips = ProctoringViolation.objects.filter(
        company=company,
        created_at__lt=cutoff,
    ).exclude(evidence_file_path="")
    for clip in expired_clips:
        _safe_delete_file(company_id=company_id_str, rel_path=clip.evidence_file_path)
        bytes_freed += int(clip.evidence_size_bytes or 0)
        clip.evidence_file_path = ""
        clip.save(update_fields=["evidence_file_path", "updated_at"])
        clips_purged += 1

    expired_attempts = TestAttempt.objects.filter(
        company=company,
        created_at__lt=cutoff,
    ).exclude(id_photo_path="")
    for attempt in expired_attempts:
        _safe_delete_file(company_id=company_id_str, rel_path=attempt.id_photo_path)
        attempt.id_photo_path = ""
        attempt.save(update_fields=["id_photo_path", "updated_at"])
        id_photos_purged += 1

    run_log = RetentionRunLog.objects.create(
        company=company,
        triggered_by=triggered_by,
        retention_days_used=retention_days,
        recordings_purged=recordings_purged,
        proctoring_clips_purged=clips_purged,
        id_photos_purged=id_photos_purged,
        bytes_freed=bytes_freed,
        notes=(
            f"Retained all scores, scorecards, violation counts, and transcripts prior to "
            f"cutoff {cutoff.date().isoformat()}."
        ),
    )

    record_audit_event(
        company=company,
        actor_user=triggered_by,
        action="privacy.retention_media_purged",
        module="privacy",
        target_type="RetentionRunLog",
        target_id=str(run_log.id),
        metadata={
            "retention_days": retention_days,
            "recordings_purged": recordings_purged,
            "proctoring_clips_purged": clips_purged,
            "id_photos_purged": id_photos_purged,
            "bytes_freed": bytes_freed,
        },
        request=request,
    )
    return run_log


def _resolve_candidate_profiles(*, company: Company, user: User) -> list[Candidate]:
    by_user = list(Candidate.objects.filter(company=company, portal_user=user))
    by_email_match = Candidate.find_by_email(company, user.email or "")
    by_email = [by_email_match] if by_email_match is not None else []
    seen: dict[str, Candidate] = {}
    for c in [*by_user, *by_email]:
        seen[str(c.id)] = c
    return list(seen.values())


def build_candidate_dpdp_export(
    *,
    company: Company,
    user: User,
    request=None,
) -> dict[str, Any]:
    """Assemble strictly scoped DPDP self-service personal data export for a Candidate user."""
    candidates = _resolve_candidate_profiles(company=company, user=user)
    cand_ids = [c.id for c in candidates]

    consents = [
        {
            "id": str(c.id),
            "consent_type": c.consent_type,
            "accepted": c.accepted,
            "policy_version": c.policy_version,
            "created_at": c.created_at.isoformat(),
        }
        for c in ConsentRecord.objects.filter(company=company, user=user).order_by("-created_at")
    ]

    profile_blocks: list[dict[str, Any]] = []
    for cand in candidates:
        try:
            phone_val = cand.get_phone_decrypted()
        except Exception:  # noqa: BLE001
            phone_val = cand.get_phone_masked()

        skills = list(
            CandidateSkill.objects.filter(company=company, candidate=cand).values_list(
                "name", flat=True
            )
        )
        apps = list(
            Application.objects.filter(company=company, candidate=cand)
            .select_related("job", "source")
            .order_by("-created_at")
        )
        app_ids = [a.id for a in apps]

        profile_blocks.append(
            {
                "candidate_id": str(cand.id),
                "full_name": cand.full_name,
                "email": cand.email,
                "phone": phone_val,
                "location": cand.location,
                "total_experience_years": cand.total_experience_years,
                "current_role": cand.current_role,
                "highest_qualification": cand.highest_qualification,
                "college_name": cand.college_name,
                "expected_ctc_inr": cand.expected_ctc_inr,
                "notice_period_days": cand.notice_period_days,
                "skills": skills,
                "applications": [
                    {
                        "application_id": str(a.id),
                        "job_title": a.job.title,
                        "source": a.source.name if a.source else "Direct",
                        "status": a.status,
                        "cv_filename": a.cv_original_filename,
                        "applied_at": a.created_at.isoformat(),
                        "status_history": [
                            {
                                "from_status": h.from_status,
                                "to_status": h.to_status,
                                "reason": h.reason,
                                "at": h.created_at.isoformat(),
                            }
                            for h in ApplicationStatusHistory.objects.filter(
                                company=company, application=a
                            ).order_by("created_at")
                        ],
                    }
                    for a in apps
                ],
                "screening_results": [
                    {
                        "job_title": s.job.title,
                        "match_score": s.match_score,
                        "final_outcome": s.final_outcome,
                        "reason_summary": s.reason_summary,
                    }
                    for s in ScreeningResult.objects.filter(
                        company=company, candidate=cand
                    ).select_related("job")
                ],
                "aptitude_attempts": [
                    {
                        "attempt_id": str(t.id),
                        "status": t.status,
                        "score_percentage": t.score_percentage,
                        "integrity_score": t.integrity_score,
                        "passed": t.passed,
                    }
                    for t in TestAttempt.objects.filter(company=company, candidate=cand)
                ],
                "interviews": [
                    {
                        "interview_id": str(iv.id),
                        "title": iv.title,
                        "status": iv.status,
                        "passed": iv.passed,
                        "transcript": getattr(getattr(iv, "transcript", None), "full_transcript_text", ""),  # noqa: E501
                        "scorecard_total": (
                            iv.scorecard.weighted_total_score
                            if hasattr(iv, "scorecard")
                            else None
                        ),
                    }
                    for iv in Interview.objects.filter(
                        company=company, candidate=cand
                    ).select_related("transcript", "scorecard")
                ],
                "round2_assessments": [
                    {
                        "attempt_id": str(r2.id),
                        "status": r2.status,
                        "total_score": float(r2.total_score),
                        "passed": r2.passed,
                    }
                    for r2 in AssessmentAttempt.objects.filter(company=company, candidate=cand)
                ],
                "offers": [
                    {
                        "offer_id": str(off.id),
                        "designation": off.designation,
                        "work_location": off.work_location,
                        "annual_ctc_inr": off.annual_ctc_inr,
                        "ctc_breakup": off.get_ctc_breakup(),
                        "status": off.status,
                        "accepted_at": off.accepted_at.isoformat() if off.accepted_at else None,
                    }
                    for off in OfferLetter.objects.filter(company=company, candidate=cand)
                ],
                "onboarding_documents": [
                    {
                        "doc_type": d.doc_type,
                        "original_filename": d.original_filename,
                        "masked_reference": d.masked_reference,
                        "status": d.status,
                        "verification_reason": d.verification_reason,
                    }
                    for d in OnboardingDocument.objects.filter(
                        company=company, application_id__in=app_ids
                    )
                ],
            }
        )

    record_audit_event(
        company=company,
        actor_user=user,
        action="privacy.candidate_data_exported",
        module="privacy",
        target_type="Candidate" if cand_ids else "User",
        target_id=str(cand_ids[0]) if cand_ids else str(user.id),
        metadata={"profile_count": len(profile_blocks)},
        request=request,
    )

    return {
        "schema_version": "dpdp-export-2026.1",
        "exported_at": timezone.now().isoformat(),
        "company_name": company.name,
        "account": {
            "user_id": str(user.id),
            "full_name": user.full_name,
            "email": user.email,
        },
        "consents": consents,
        "candidate_profiles": profile_blocks,
    }


@transaction.atomic
def anonymize_and_delete_candidate_data(
    *,
    company: Company,
    user: User,
    reason: str,
    request=None,
) -> CandidateDeletionRequest:
    """Erase candidate PII, purge stored files/recordings, and deactivate login per DPDP."""
    cleaned_reason = (reason or "").strip()
    if not cleaned_reason:
        raise DjangoValidationError("A written reason is required to request account deletion.")

    candidates = _resolve_candidate_profiles(company=company, user=user)
    company_id_str = str(company.id)
    email_digest = hashlib.sha256((user.email or "").strip().lower().encode("utf-8")).hexdigest()
    files_removed = 0
    primary_cand_id = candidates[0].id if candidates else user.id

    for cand in candidates:
        apps = list(Application.objects.filter(company=company, candidate=cand))
        for app in apps:
            if app.cv_file_path:
                _safe_delete_file(company_id=company_id_str, rel_path=app.cv_file_path)
                files_removed += 1
            app.cv_file_path = ""
            app.cv_original_filename = ""
            app.cv_sha256 = ""
            app.notes = ""
            app.referral_name = ""
            if app.status not in {
                ApplicationStatus.JOINED,
                ApplicationStatus.REJECTED,
                ApplicationStatus.NOT_QUALIFIED,
                ApplicationStatus.WITHDRAWN,
            }:
                app.status = ApplicationStatus.WITHDRAWN
            app.save()

        for attempt in TestAttempt.objects.filter(company=company, candidate=cand):
            if attempt.id_photo_path:
                _safe_delete_file(company_id=company_id_str, rel_path=attempt.id_photo_path)
                files_removed += 1
                attempt.id_photo_path = ""
                attempt.save(update_fields=["id_photo_path", "updated_at"])
            for clip in ProctoringViolation.objects.filter(company=company, attempt=attempt):
                if clip.evidence_file_path:
                    _safe_delete_file(
                        company_id=company_id_str, rel_path=clip.evidence_file_path
                    )
                    files_removed += 1
                    clip.evidence_file_path = ""
                    clip.save(update_fields=["evidence_file_path", "updated_at"])

        for iv in Interview.objects.filter(company=company, candidate=cand):
            for rec in InterviewRecording.objects.filter(company=company, interview=iv):
                if rec.file_path:
                    _safe_delete_file(company_id=company_id_str, rel_path=rec.file_path)
                    files_removed += 1
                    rec.file_path = ""
                    rec.save(update_fields=["file_path", "updated_at"])
            InterviewTranscript.objects.filter(company=company, interview=iv).update(
                full_transcript_text="[Redacted following DPDP deletion request]",
                turns_json=[],
            )

        for off in OfferLetter.objects.filter(company=company, candidate=cand):
            if off.pdf_file_path:
                _safe_delete_file(company_id=company_id_str, rel_path=off.pdf_file_path)
                files_removed += 1
            off.pdf_file_path = ""
            off.rendered_html = ""
            off.ctc_breakup_encrypted = ""
            off.accepted_ip = None
            off.save()

        for doc in OnboardingDocument.objects.filter(company=company, candidate=cand):
            if doc.file_path:
                _safe_delete_file(company_id=company_id_str, rel_path=doc.file_path)
                files_removed += 1
            doc.file_path = ""
            doc.original_filename = ""
            doc.sha256 = ""
            doc.sensitive_metadata_encrypted = ""
            doc.masked_reference = ""
            doc.save()

        OnboardingRecord.objects.filter(company=company, candidate=cand).update(notes="")

        cand.full_name = f"Deleted Candidate ({cand.id.hex[:6]})"
        cand.email = f"deleted-{cand.id.hex[:12]}@anonymized.invalid"
        cand.phone_encrypted = ""
        cand.phone_hmac = ""
        cand.phone_last4 = ""
        cand.location = ""
        cand.current_role = ""
        cand.current_company = ""
        cand.college_name = ""
        cand.availability = ""
        cand.summary = ""
        cand.parsed_cv_text = ""
        cand.projects_json = []
        cand.work_history_json = []
        cand.cv_embedding_json = []
        cand.expected_ctc_inr = None
        cand.is_talent_pool = False
        cand.portal_user = None
        cand.save()

    ConsentRecord.objects.create(
        company=company,
        user=user,
        consent_type=ConsentRecord.ConsentType.DATA_USE,
        accepted=False,
        ip_address=request.META.get("REMOTE_ADDR") if request else None,
    )

    user.full_name = f"Deleted User ({user.id.hex[:6]})"
    user.email = f"deleted-user-{user.id.hex[:12]}@anonymized.invalid"
    user.phone_encrypted = ""
    user.phone_hmac = ""
    user.phone_last4 = ""
    user.is_active = False
    user.set_unusable_password()
    user.save()

    del_req = CandidateDeletionRequest.objects.create(
        company=company,
        candidate_id_ref=primary_cand_id,
        candidate_email_hash=email_digest,
        reason=cleaned_reason,
        status=CandidateDeletionRequest.DeletionStatus.COMPLETED,
        files_removed_count=files_removed,
    )
    record_audit_event(
        company=company,
        actor_user=None,
        actor_email="dpdp-erasure@anonymized.invalid",
        actor_role="Candidate",
        portal_scope="candidate",
        action="privacy.candidate_data_deleted",
        module="privacy",
        target_type="CandidateDeletionRequest",
        target_id=str(del_req.id),
        reason=cleaned_reason,
        metadata={"files_removed_count": files_removed, "profiles_erased": len(candidates)},
        request=request,
    )
    return del_req
