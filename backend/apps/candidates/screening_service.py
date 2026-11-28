"""Screening orchestration service uniting private CV parsing, AI Gateway, fraud checks & audit."""

from __future__ import annotations

from uuid import uuid4

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import PortalType, User
from apps.ai_gateway.service import get_ai_gateway
from apps.candidates.models import (
    Candidate,
    CandidateSkill,
    ScreeningOutcome,
    ScreeningResult,
    TalentPoolEntry,
)
from apps.candidates.parsers import compute_text_jaccard_similarity, parse_application_cv
from apps.core.messaging import dispatch_message
from apps.jobs.models import Application, ApplicationStatus, ApplicationStatusHistory, Job
from apps.tenants.models import Notification
from apps.tenants.services import record_audit_event


def _detect_intra_tenant_copied_cv(
    *,
    company_id,
    application: Application,
    sanitized_text: str,
) -> tuple[list[dict[str, str]], float, str | None]:
    """Compare CV SHA-256 and n-gram similarity strictly within the same company_id."""
    flags: list[dict[str, str]] = []
    max_sim = 0.0
    matched_app_id: str | None = None

    # 1. Exact binary SHA-256 duplicate on a different candidate in same company
    if application.cv_sha256:
        hash_match = (
            Application.objects.filter(
                company_id=company_id,
                cv_sha256=application.cv_sha256,
            )
            .exclude(candidate_id=application.candidate_id)
            .first()
        )
        if hash_match is not None:
            max_sim = 1.0
            matched_app_id = str(hash_match.id)
            flags.append(
                {
                    "flag_type": "copied_cv_hash",
                    "severity": "high",
                    "details": (
                        "Uploaded CV checksum matches another candidate application "
                        f"({hash_match.id})."
                    ),
                }
            )

    # 2. Text n-gram similarity against parsed CVs of other candidates in same company
    other_cands = (
        Candidate.objects.filter(company_id=company_id)
        .exclude(id=application.candidate_id)
        .exclude(parsed_cv_text="")
        .only("id", "parsed_cv_text")[:150]
    )
    for other in other_cands:
        sim = compute_text_jaccard_similarity(sanitized_text, other.parsed_cv_text)
        if sim > max_sim:
            max_sim = sim
        if sim >= 0.85:
            other_app = (
                Application.objects.filter(company_id=company_id, candidate_id=other.id)
                .order_by("-created_at")
                .first()
            )
            if other_app and not matched_app_id:
                matched_app_id = str(other_app.id)
            flags.append(
                {
                    "flag_type": "high_text_similarity",
                    "severity": "high",
                    "details": (
                        f"CV text similarity is {round(sim * 100, 1)}% against another "
                        f"candidate profile ({other.id}) in this company."
                    ),
                }
            )
            break

    return flags, max_sim, matched_app_id


@transaction.atomic
def run_application_screening(
    *,
    application: Application,
    actor_user: User | None = None,
    request=None,
) -> ScreeningResult:
    """Parse CV, sync candidate profile & skills, score via Shared AI Gateway, and apply rules."""
    company = application.company
    job = application.job
    candidate = application.candidate
    if job.company_id != company.id or candidate.company_id != company.id:
        raise DjangoValidationError("Cross-tenant application screening is prohibited.")

    parsed = parse_application_cv(
        company_id=str(company.id),
        cv_file_path=application.cv_file_path,
        cv_original_filename=application.cv_original_filename,
        fallback_notes="\n".join(filter(None, [application.notes, candidate.summary])),
        job_skills=list(job.skills_json or []),
    )

    copy_flags, max_sim, matched_app_id = _detect_intra_tenant_copied_cv(
        company_id=company.id,
        application=application,
        sanitized_text=parsed.sanitized_text,
    )
    all_flags = (
        copy_flags
        + parsed.impossible_date_flags
        + parsed.overlapping_job_flags
        + parsed.prompt_injection_flags
    )

    gateway = get_ai_gateway()
    eval_output = gateway.evaluate_resume_match(
        company=company,
        job=job,
        application_id=str(application.id),
        candidate_profile={
            "full_name": candidate.full_name,
            "college_name": parsed.college_name or candidate.college_name,
            "location": parsed.location or candidate.location,
            "total_experience_years": (
                parsed.total_experience_years or candidate.total_experience_years
            ),
            "highest_qualification": (
                parsed.highest_qualification or candidate.highest_qualification
            ),
        },
        parsed_cv=parsed.to_dict(),
    )

    # Embed & update Candidate structured profile (protected attributes already scrubbed)
    cv_vector, _ = gateway.embed_text(
        company=company,
        text=parsed.sanitized_text,
        target_type="Candidate",
        target_id=str(candidate.id),
        module="cv_parse",
    )
    candidate.location = parsed.location or candidate.location
    if parsed.total_experience_years > 0:
        candidate.total_experience_years = parsed.total_experience_years
    candidate.current_role = parsed.current_role or candidate.current_role
    candidate.highest_qualification = (
        parsed.highest_qualification or candidate.highest_qualification
    )
    candidate.college_name = parsed.college_name or candidate.college_name
    if parsed.projects:
        candidate.projects_json = parsed.projects
    if parsed.work_history:
        candidate.work_history_json = parsed.work_history
    candidate.parsed_cv_text = parsed.sanitized_text
    candidate.parsed_cv_source = parsed.extraction_method
    candidate.parsed_cv_at = timezone.now()
    candidate.cv_embedding_json = cv_vector
    candidate.save()

    # Upsert extracted CandidateSkill rows
    for skill_name in parsed.skills:
        norm = skill_name.strip().lower()[:80]
        if not norm:
            continue
        CandidateSkill.objects.update_or_create(
            candidate=candidate,
            normalized_name=norm,
            defaults={
                "company": company,
                "name": skill_name.strip()[:80],
                "source": "cv_parsed",
            },
        )

    screening_obj, _ = ScreeningResult.objects.update_or_create(
        application=application,
        defaults={
            "company": company,
            "job": job,
            "candidate": candidate,
            "ai_evaluation": eval_output.ai_evaluation,
            "model_version": eval_output.model_version,
            "match_score": eval_output.match_score,
            "component_scores_json": eval_output.component_scores,
            "matched_skills_json": eval_output.matched_skills,
            "missing_skills_json": eval_output.missing_skills,
            "experience_gap_years": eval_output.experience_gap_years,
            "evidence_lines_json": eval_output.evidence_lines,
            "reason_summary": eval_output.reason_summary,
            "recommended_outcome": eval_output.recommended_outcome,
            "final_outcome": eval_output.recommended_outcome,
            "fake_cv_flagged": len(all_flags) > 0,
            "fake_cv_flags_json": all_flags,
            "similarity_score": max_sim,
            "similarity_matched_application_id": matched_app_id,
            "overridden_by": None,
            "override_reason": "",
            "overridden_at": None,
        },
    )
    screening_obj.full_clean()

    # Map AI outcome -> exact ApplicationStatus
    outcome_status_map = {
        ScreeningOutcome.SHORTLISTED: ApplicationStatus.SHORTLISTED,
        ScreeningOutcome.RECRUITER_REVIEW: ApplicationStatus.SCREENED,
        ScreeningOutcome.NOT_QUALIFIED: ApplicationStatus.NOT_QUALIFIED,
    }
    target_app_status = outcome_status_map[eval_output.recommended_outcome]
    prev_status = application.status
    if prev_status != target_app_status:
        application.status = target_app_status
        application.save(update_fields=["status", "updated_at"])
        ApplicationStatusHistory.objects.create(
            company=company,
            application=application,
            from_status=prev_status,
            to_status=target_app_status,
            changed_by=actor_user,
            reason=f"AI Screening: {eval_output.reason_summary}",
        )

    record_audit_event(
        company=company,
        actor_user=actor_user,
        actor_email=actor_user.email if actor_user else "ai_gateway@system",
        portal_scope=actor_user.portal_type if actor_user else "system",
        action="screening.completed",
        module="screening",
        target_type="ScreeningResult",
        target_id=str(screening_obj.id),
        reason=eval_output.reason_summary,
        metadata={
            "application_id": str(application.id),
            "job_id": str(job.id),
            "match_score": eval_output.match_score,
            "recommended_outcome": eval_output.recommended_outcome,
            "fake_cv_flagged": screening_obj.fake_cv_flagged,
            "redacted_demographic_count": parsed.redacted_demographic_count,
            "extraction_method": parsed.extraction_method,
        },
        request=request,
    )

    if eval_output.recommended_outcome in {
        ScreeningOutcome.SHORTLISTED,
        ScreeningOutcome.NOT_QUALIFIED,
    }:
        subj = (
            f"Application Shortlisted: {job.title}"
            if eval_output.recommended_outcome == ScreeningOutcome.SHORTLISTED
            else f"Application Update: {job.title}"
        )
        dispatch_message(
            company=company,
            channel="email",
            recipient=candidate.email,
            subject=subj,
            body=eval_output.reason_summary,
            template_code=f"screening_{eval_output.recommended_outcome}",
            idempotency_key=(
                f"screen-notify:{company.id}:{application.id}:{eval_output.recommended_outcome}"
            ),
            metadata={"job_id": str(job.id), "application_id": str(application.id)},
        )

    if eval_output.recommended_outcome == ScreeningOutcome.RECRUITER_REVIEW or all_flags:
        Notification.objects.create(
            company=company,
            recipient_user=job.created_by,
            portal_scope=PortalType.STAFF,
            title=f"Screening review needed: {job.title}",
            message=(
                f"Score {eval_output.match_score}% ({eval_output.recommended_outcome}); "
                f"flags: {len(all_flags)}."
            ),
        )

    return screening_obj


@transaction.atomic
def override_screening_result(
    *,
    screening_result: ScreeningResult,
    target_outcome: str,
    actor: User,
    reason: str,
    request=None,
) -> ScreeningResult:
    """Apply recruiter/HR human override requiring a written reason & immutable audit log."""
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise DjangoValidationError("A written override reason is mandatory.")
    if target_outcome not in ScreeningOutcome.values:
        raise DjangoValidationError(f"Invalid screening outcome: '{target_outcome}'.")
    if actor.company_id != screening_result.company_id:
        raise DjangoValidationError("Cross-tenant screening override is prohibited.")

    previous_outcome = screening_result.final_outcome
    screening_result.final_outcome = target_outcome
    screening_result.overridden_by = actor
    screening_result.override_reason = clean_reason
    screening_result.overridden_at = timezone.now()
    screening_result.full_clean()
    screening_result.save(
        update_fields=[
            "final_outcome",
            "overridden_by",
            "override_reason",
            "overridden_at",
            "updated_at",
        ]
    )

    outcome_to_app_status = {
        ScreeningOutcome.SHORTLISTED: ApplicationStatus.SHORTLISTED,
        ScreeningOutcome.RECRUITER_REVIEW: ApplicationStatus.SCREENED,
        ScreeningOutcome.NOT_QUALIFIED: ApplicationStatus.NOT_QUALIFIED,
        ScreeningOutcome.REJECTED: ApplicationStatus.REJECTED,
    }
    app = screening_result.application
    prev_app_status = app.status
    next_app_status = outcome_to_app_status[target_outcome]
    app.status = next_app_status
    app.save(update_fields=["status", "updated_at"])
    ApplicationStatusHistory.objects.create(
        company=screening_result.company,
        application=app,
        from_status=prev_app_status,
        to_status=next_app_status,
        changed_by=actor,
        reason=(
            f"Manual screening override ({previous_outcome} -> {target_outcome}): {clean_reason}"
        ),
    )

    record_audit_event(
        company=screening_result.company,
        actor_user=actor,
        action="screening.overridden",
        module="screening",
        target_type="ScreeningResult",
        target_id=str(screening_result.id),
        reason=clean_reason,
        metadata={
            "previous_outcome": previous_outcome,
            "new_outcome": target_outcome,
            "application_id": str(app.id),
        },
        request=request,
    )

    if target_outcome in {ScreeningOutcome.SHORTLISTED, ScreeningOutcome.REJECTED}:
        dispatch_message(
            company=screening_result.company,
            channel="email",
            recipient=screening_result.candidate.email,
            subject=f"Application Status Update: {screening_result.job.title}",
            body=f"Your application status is now {target_outcome.replace('_', ' ')}.",
            template_code=f"override_{target_outcome}",
            idempotency_key=f"override-notify:{screening_result.id}:{uuid4()}",
            metadata={"screening_id": str(screening_result.id)},
        )

    return screening_result


@transaction.atomic
def screen_job_applications(*, job: Job, actor_user: User | None = None) -> list[ScreeningResult]:
    """Screen all active applications for a job requisition inside the tenant."""
    apps = (
        Application.objects.filter(company_id=job.company_id, job=job)
        .select_related("company", "job", "candidate")
        .order_by("-created_at")
    )
    results: list[ScreeningResult] = []
    for app in apps:
        results.append(run_application_screening(application=app, actor_user=actor_user))
    return results


@transaction.atomic
def add_candidate_to_talent_pool(
    *,
    candidate: Candidate,
    actor: User,
    category: str = "General Bench",
    tags: list[str] | None = None,
    notes: str = "",
) -> TalentPoolEntry:
    entry, _ = TalentPoolEntry.objects.update_or_create(
        company=candidate.company,
        candidate=candidate,
        defaults={
            "added_by": actor,
            "category": category.strip() or "General Bench",
            "tags_json": tags or [],
            "notes": notes.strip(),
            "is_active": True,
        },
    )
    candidate.is_talent_pool = True
    candidate.save(update_fields=["is_talent_pool", "updated_at"])
    record_audit_event(
        company=candidate.company,
        actor_user=actor,
        action="candidate.talent_pool_added",
        module="candidates",
        target_type="Candidate",
        target_id=str(candidate.id),
        metadata={"category": entry.category, "tags": entry.tags_json},
    )
    return entry
