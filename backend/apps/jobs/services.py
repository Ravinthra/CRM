"""Business services for Job lifecycle, publishing, duplicate detection, and CV ingestion."""

from __future__ import annotations

import re
from uuid import uuid4

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import ConsentRecord, PortalType, User
from apps.candidates.models import Candidate
from apps.core.crypto import compute_phone_hmac, normalize_indian_phone
from apps.core.storage import store_cv_bytes
from apps.jobs.jobs import notify_application_received, notify_job_published
from apps.jobs.models import (
    Application,
    ApplicationStatus,
    ApplicationStatusHistory,
    EmailIngestionRecord,
    Job,
    JobRound,
    JobRoundType,
    JobSource,
    JobStatus,
    JobStatusHistory,
)
from apps.tenants.models import Company, Notification
from apps.tenants.services import record_audit_event

DEFAULT_JOB_SOURCES: list[tuple[str, str, str]] = [
    ("career_page", "Company Career Page", "organic"),
    ("naukri_feed", "Naukri Job Feed", "job_board"),
    ("linkedin_feed", "LinkedIn Job Feed", "job_board"),
    ("indeed_feed", "Indeed Job Feed", "job_board"),
    ("whatsapp", "WhatsApp Application", "messaging"),
    ("referral", "Employee Referral", "referral"),
    ("email_ingestion", "Application Email Inbox", "email"),
    ("bulk_upload", "Recruiter Bulk CV Upload", "internal"),
]


class DuplicateJobApplicationError(Exception):
    """Raised when the same candidate applies a second time to the same job."""

    def __init__(self, candidate: Candidate, existing_application: Application, reason: str):
        self.candidate = candidate
        self.existing_application = existing_application
        self.reason = reason
        super().__init__(reason)


def ensure_default_sources(company: Company) -> dict[str, JobSource]:
    """Ensure standard recruitment source channels exist for a tenant company."""
    sources: dict[str, JobSource] = {}
    for code, name, source_type in DEFAULT_JOB_SOURCES:
        src, _ = JobSource.objects.get_or_create(
            company=company,
            code=code,
            defaults={"name": name, "source_type": source_type},
        )
        sources[code] = src
    return sources


def generate_unique_job_slug(company: Company, title: str) -> str:
    base = slugify(title)[:110] or "job-opening"
    slug = base
    idx = 2
    while Job.objects.filter(company=company, slug=slug).exists():
        slug = f"{base[:100]}-{idx}"
        idx += 1
    return slug


DEFAULT_ROUNDS: list[tuple[int, str, str, int, int]] = [
    (1, JobRoundType.SCREENING, "AI Resume Screening", 60, 0),
    (2, JobRoundType.APTITUDE, "Proctored Aptitude Test", 51, 45),
    (3, JobRoundType.AI_ROUND_1, "AI Technical Interview (Round 1)", 60, 25),
    (4, JobRoundType.ROUND_2_PRACTICAL, "Coding & Practical (Round 2)", 60, 60),
    (5, JobRoundType.HR_INTERVIEW, "HR Interview", 60, 30),
]


@transaction.atomic
def create_job_with_rounds(
    *,
    company: Company,
    created_by: User,
    validated_data: dict,
    rounds_data: list[dict] | None = None,
    request=None,
) -> Job:
    """Create a tenant-scoped Job requisition and its configured rounds."""
    ensure_default_sources(company)
    slug = validated_data.pop("slug", "") or generate_unique_job_slug(
        company,
        validated_data["title"],
    )
    job = Job(company=company, created_by=created_by, slug=slug, **validated_data)
    job.full_clean()
    job.save()

    if rounds_data:
        for idx, item in enumerate(rounds_data, start=1):
            round_obj = JobRound(
                company=company,
                job=job,
                round_number=item.get("round_number") or idx,
                round_type=item["round_type"],
                name=item["name"],
                pass_mark=item.get("pass_mark", 60),
                duration_minutes=item.get("duration_minutes", 30),
                is_required=item.get("is_required", True),
            )
            round_obj.full_clean()
            round_obj.save()
    else:
        for num, r_type, r_name, pass_mark, duration in DEFAULT_ROUNDS:
            if r_type == JobRoundType.CLIENT_REVIEW and not job.is_agency_job:
                continue
            JobRound.objects.create(
                company=company,
                job=job,
                round_number=num,
                round_type=r_type,
                name=r_name,
                pass_mark=pass_mark,
                duration_minutes=duration,
            )

    JobStatusHistory.objects.create(
        company=company,
        job=job,
        from_status="",
        to_status=job.status,
        changed_by=created_by,
        reason="Job requisition created",
    )
    record_audit_event(
        company=company,
        actor_user=created_by,
        action="job.created",
        module="jobs",
        target_type="Job",
        target_id=str(job.id),
        metadata={"title": job.title, "status": job.status},
        request=request,
    )
    return job


@transaction.atomic
def transition_job_status(
    *,
    job: Job,
    to_status: str,
    actor: User,
    reason: str = "",
    approve_and_publish: bool = False,
    request=None,
) -> Job:
    """Validate and perform a job status transition with immutable history & audit."""
    previous = job.status
    allowed_map = {
        JobStatus.DRAFT: {
            JobStatus.PENDING_APPROVAL,
            JobStatus.CLOSED_CANCELLED,
        },
        JobStatus.PENDING_APPROVAL: {
            JobStatus.OPEN,
            JobStatus.DRAFT,
            JobStatus.CLOSED_CANCELLED,
        },
        JobStatus.OPEN: {
            JobStatus.ON_HOLD,
            JobStatus.CLOSED_FILLED,
            JobStatus.CLOSED_CANCELLED,
        },
        JobStatus.ON_HOLD: {
            JobStatus.OPEN,
            JobStatus.CLOSED_FILLED,
            JobStatus.CLOSED_CANCELLED,
        },
        JobStatus.CLOSED_FILLED: set(),
        JobStatus.CLOSED_CANCELLED: set(),
    }
    if to_status not in allowed_map.get(previous, set()):
        raise DjangoValidationError(f"Cannot transition job from '{previous}' to '{to_status}'.")

    now = timezone.now()
    job.status = to_status
    update_fields = ["status", "updated_at"]
    if approve_and_publish and to_status == JobStatus.OPEN:
        job.approved_by = actor
        job.approved_at = now
        job.published_at = now
        update_fields.extend(["approved_by", "approved_at", "published_at"])
    job.save(update_fields=update_fields)

    JobStatusHistory.objects.create(
        company=job.company,
        job=job,
        from_status=previous,
        to_status=to_status,
        changed_by=actor,
        reason=reason,
    )
    record_audit_event(
        company=job.company,
        actor_user=actor,
        action="job.approved_published" if approve_and_publish else "job.status_changed",
        module="jobs",
        target_type="Job",
        target_id=str(job.id),
        reason=reason,
        metadata={"from_status": previous, "to_status": to_status},
        request=request,
    )

    if to_status == JobStatus.PENDING_APPROVAL:
        Notification.objects.create(
            company=job.company,
            portal_scope=PortalType.STAFF,
            title=f"Job approval requested: {job.title}",
            message=f"{actor.full_name} submitted '{job.title}' for approval.",
        )
    elif to_status == JobStatus.OPEN:
        Notification.objects.create(
            company=job.company,
            recipient_user=job.created_by,
            portal_scope=PortalType.STAFF,
            title=f"Job published: {job.title}",
            message=f"'{job.title}' is now Open and published to selected channels.",
        )
        transaction.on_commit(
            lambda: notify_job_published(
                company_id=str(job.company_id), job_id=str(job.id)
            )
        )
    return (
        Job.objects.select_related("created_by", "approved_by")
        .prefetch_related("rounds", "status_history__changed_by")
        .annotate(applications_count=Count("applications"))
        .get(id=job.id)
    )


@transaction.atomic
def submit_application(
    *,
    job: Job,
    full_name: str,
    email: str,
    phone: str = "",
    source_code: str = "career_page",
    consent_accepted: bool = False,
    cv_file=None,
    referral_name: str = "",
    notes: str = "",
    actor_user: User | None = None,
    require_open_job: bool = True,
    request=None,
) -> Application:
    """Create an application with tenant duplicate detection and secure CV upload."""
    if require_open_job and job.status != JobStatus.OPEN:
        raise DjangoValidationError("Applications are accepted only for Open jobs.")

    company = job.company
    normalized_email = (email or "").strip().lower()
    if not normalized_email:
        raise DjangoValidationError("Candidate email is required.")

    normalized_phone = ""
    phone_hmac = ""
    if phone and phone.strip():
        normalized_phone = normalize_indian_phone(phone)
        phone_hmac = compute_phone_hmac(str(company.id), normalized_phone)

    sources = ensure_default_sources(company)
    source = sources.get(source_code) or sources["career_page"]

    # Duplicate check within the same company by email HMAC OR +91 phone HMAC
    email_match = Candidate.find_by_email(company, normalized_email)
    phone_match = (
        Candidate.objects.filter(company=company, phone_hmac=phone_hmac).first()
        if phone_hmac
        else None
    )

    matched_reasons: list[str] = []
    candidate = email_match or phone_match
    if email_match is not None:
        matched_reasons.append("email")
    if phone_match is not None:
        if email_match is not None and phone_match.id != email_match.id:
            # Both email and phone belong to existing records; link to email record & note conflict
            matched_reasons.append("phone (separate profile detected)")
        else:
            matched_reasons.append("phone")

    duplicate_detected = candidate is not None
    duplicate_reason = (
        f"Linked to existing candidate via {', '.join(matched_reasons)}"
        if duplicate_detected
        else ""
    )

    if candidate is None:
        candidate = Candidate(
            company=company,
            full_name=full_name.strip(),
            email=normalized_email,
            primary_source_code=source.code,
        )
        if normalized_phone:
            candidate.set_phone(normalized_phone)
        portal_user = User.objects.filter(
            company=company,
            email=normalized_email,
            portal_type=PortalType.CANDIDATE,
        ).first()
        candidate.portal_user = portal_user
        candidate.full_clean()
        candidate.save()
    else:
        should_refresh_phone = False
        if normalized_phone:
            if not candidate.phone_encrypted:
                should_refresh_phone = True
            else:
                try:
                    candidate.get_phone_decrypted()
                except RuntimeError:
                    should_refresh_phone = True
        if should_refresh_phone:
            candidate.set_phone(normalized_phone)
            candidate.save(
                update_fields=["phone_encrypted", "phone_hmac", "phone_last4", "updated_at"]
            )

    existing_app = Application.objects.filter(job=job, candidate=candidate).first()
    if existing_app is not None:
        raise DuplicateJobApplicationError(
            candidate=candidate,
            existing_application=existing_app,
            reason=(
                f"Candidate already applied to this job ({duplicate_reason or 'existing record'})."
            ),
        )

    app_id = uuid4()
    cv_kwargs: dict = {}
    if cv_file is not None:
        raw_bytes = cv_file.read()
        stored = store_cv_bytes(
            company_id=str(company.id),
            application_id=str(app_id),
            filename=getattr(cv_file, "name", "resume.pdf"),
            content_type=getattr(cv_file, "content_type", ""),
            raw_bytes=raw_bytes,
        )
        cv_kwargs = {
            "cv_file_path": stored.relative_path,
            "cv_original_filename": stored.original_filename,
            "cv_content_type": stored.content_type,
            "cv_size_bytes": stored.size_bytes,
            "cv_sha256": stored.sha256,
        }

    application = Application(
        id=app_id,
        company=company,
        job=job,
        candidate=candidate,
        source=source,
        created_by=actor_user,
        status=ApplicationStatus.APPLIED,
        duplicate_detected=duplicate_detected,
        duplicate_match_reason=duplicate_reason,
        referral_name=referral_name.strip(),
        notes=notes.strip(),
        consent_accepted=consent_accepted,
        **cv_kwargs,
    )
    application.full_clean()
    application.save()

    ApplicationStatusHistory.objects.create(
        company=company,
        application=application,
        from_status="",
        to_status=ApplicationStatus.APPLIED,
        changed_by=actor_user,
        reason=(
            f"Submitted via {source.name}. {duplicate_reason}".strip()
        ),
    )

    if consent_accepted and candidate.portal_user_id:
        ConsentRecord.objects.create(
            company=company,
            user=candidate.portal_user,
            consent_type=ConsentRecord.ConsentType.DATA_USE,
            accepted=True,
            ip_address=request.META.get("REMOTE_ADDR") if request else None,
            user_agent=(request.META.get("HTTP_USER_AGENT", "")[:255] if request else ""),
        )

    Notification.objects.create(
        company=company,
        recipient_user=job.created_by,
        portal_scope=PortalType.STAFF,
        title=f"New application: {job.title}",
        message=(
            f"{candidate.full_name} applied via {source.name}."
            + (" (Duplicate candidate linked)" if duplicate_detected else "")
        ),
    )
    record_audit_event(
        company=company,
        actor_user=actor_user,
        actor_email=actor_user.email if actor_user else normalized_email,
        portal_scope=actor_user.portal_type if actor_user else "public_career",
        action="application.submitted",
        module="applications",
        target_type="Application",
        target_id=str(application.id),
        metadata={
            "job_id": str(job.id),
            "candidate_id": str(candidate.id),
            "duplicate_detected": duplicate_detected,
            "source": source.code,
        },
        request=request,
    )
    transaction.on_commit(
        lambda: notify_application_received(
            company_id=str(company.id),
            application_id=str(application.id),
        )
    )
    return application


@transaction.atomic
def transition_application_status(
    *,
    application: Application,
    to_status: str,
    actor: User,
    reason: str = "",
    request=None,
) -> Application:
    """Update application status and append immutable ApplicationStatusHistory."""
    previous = application.status
    application.status = to_status
    application.save(update_fields=["status", "updated_at"])

    ApplicationStatusHistory.objects.create(
        company=application.company,
        application=application,
        from_status=previous,
        to_status=to_status,
        changed_by=actor,
        reason=reason,
    )
    record_audit_event(
        company=application.company,
        actor_user=actor,
        action="application.status_changed",
        module="applications",
        target_type="Application",
        target_id=str(application.id),
        reason=reason,
        metadata={"from_status": previous, "to_status": to_status},
        request=request,
    )
    return (
        Application.objects.select_related("job", "candidate", "source")
        .prefetch_related("status_history__changed_by")
        .get(id=application.id)
    )


def _extract_job_slug_from_subject(subject: str, explicit_slug: str = "") -> str:
    if explicit_slug:
        return explicit_slug.strip()
    match = re.search(r"\[job:([a-z0-9-]+)\]", subject or "", flags=re.IGNORECASE)
    return match.group(1).lower() if match else ""


@transaction.atomic
def ingest_application_email(
    *,
    company: Company,
    message_id: str,
    sender_email: str,
    sender_name: str,
    subject: str,
    phone: str = "",
    job_slug: str = "",
    cv_file=None,
    actor_user: User | None = None,
    request=None,
) -> tuple[EmailIngestionRecord, bool]:
    """Idempotently ingest an application email into a job application."""
    existing = EmailIngestionRecord.objects.filter(
        company=company,
        message_id=message_id,
    ).first()
    if existing is not None:
        return existing, True

    target_slug = _extract_job_slug_from_subject(subject, job_slug)
    job = Job.objects.filter(
        company=company,
        slug=target_slug,
        status=JobStatus.OPEN,
    ).first()
    if job is None:
        rec = EmailIngestionRecord.objects.create(
            company=company,
            message_id=message_id,
            sender_email=sender_email.lower(),
            subject=subject[:255],
            status="failed",
            error_message=f"No open job matched slug '{target_slug}'.",
        )
        return rec, False

    try:
        app = submit_application(
            job=job,
            full_name=sender_name or sender_email.split("@")[0],
            email=sender_email,
            phone=phone,
            source_code="email_ingestion",
            consent_accepted=True,
            cv_file=cv_file,
            notes=f"Ingested from email subject: {subject[:200]}",
            actor_user=actor_user,
            request=request,
        )
        rec = EmailIngestionRecord.objects.create(
            company=company,
            message_id=message_id,
            sender_email=sender_email.lower(),
            subject=subject[:255],
            job=job,
            application=app,
            status="processed",
        )
        return rec, False
    except DuplicateJobApplicationError as dup:
        rec = EmailIngestionRecord.objects.create(
            company=company,
            message_id=message_id,
            sender_email=sender_email.lower(),
            subject=subject[:255],
            job=job,
            application=dup.existing_application,
            status="duplicate_linked",
            error_message=dup.reason,
        )
        return rec, False
