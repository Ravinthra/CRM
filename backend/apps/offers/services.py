"""Business services for M7 Offer Letters, OTP Acceptance, and 7-Document Onboarding."""

from __future__ import annotations

import secrets
from datetime import date, timedelta
from pathlib import Path

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import PortalType, User
from apps.core.crypto import hash_otp, verify_otp_hash
from apps.core.messaging import dispatch_message
from apps.core.storage import (
    issue_scoped_download_token,
    read_tenant_private_bytes,
    store_tenant_private_bytes,
    verify_scoped_download_token,
)
from apps.hiring.models import HireConfidenceReport
from apps.interviews.models import InterviewScorecard
from apps.jobs.models import Application, ApplicationStatus, Job
from apps.jobs.services import transition_application_status
from apps.offers.models import (
    ONBOARDING_DOC_ORDER,
    OfferLetter,
    OfferOTPChallenge,
    OfferStatus,
    OfferTemplate,
    OnboardingDocStatus,
    OnboardingDocument,
    OnboardingRecord,
)
from apps.offers.pdf import render_offer_letter_pdf
from apps.offers.tasks import send_offer_notification_task
from apps.tenants.models import Company, Notification
from apps.tenants.services import record_audit_event

MAX_ONBOARDING_DOC_BYTES = 10 * 1024 * 1024
ALLOWED_ONBOARDING_EXTS: dict[str, tuple[str, ...]] = {
    ".pdf": ("application/pdf",),
    ".png": ("image/png",),
    ".jpg": ("image/jpeg", "image/jpg"),
    ".jpeg": ("image/jpeg", "image/jpg"),
}
OFFER_OTP_TTL_SECONDS = 600


def _client_ip(request) -> str | None:
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def ensure_default_offer_template(company: Company, *, created_by: User | None = None) -> OfferTemplate:  # noqa: E501
    tpl = OfferTemplate.objects.filter(company=company, is_default=True).first()
    if tpl is not None:
        return tpl
    tpl, _ = OfferTemplate.objects.get_or_create(
        company=company,
        name="Standard India Full-Time Offer Letter",
        defaults={
            "created_by": created_by,
            "designation": "Engineering / Professional",
            "html_body": (
                "<p>Dear {{candidate_name}}, we are delighted to extend a formal employment offer "
                "for the role of <strong>{{designation}}</strong> with {{company_name}}, starting "
                "{{joining_date}} at {{work_location}} with annual CTC {{annual_ctc_inr}}.</p>"
            ),
            "terms_and_conditions": (
                "1. Employment is subject to completion of 6 months probation and background verification.\n"  # noqa: E501
                "2. Notice period post confirmation is 60 days.\n"
                "3. Submission of all 7 onboarding verification documents is required prior to joining."  # noqa: E501
            ),
            "default_probation_months": 6,
            "is_default": True,
        },
    )
    return tpl


def normalize_ctc_breakup(
    annual_ctc_inr: int,
    custom_breakup: dict[str, int] | None = None,
) -> dict[str, int]:
    """Validate custom INR CTC components or compute standard breakup summing to annual_ctc_inr."""
    if annual_ctc_inr <= 0:
        raise DjangoValidationError("Annual INR CTC must be greater than zero.")
    if custom_breakup:
        cleaned = {str(k): int(v) for k, v in custom_breakup.items() if int(v) >= 0}
        if not cleaned:
            raise DjangoValidationError("CTC breakup must contain positive components.")
        total = sum(cleaned.values())
        if total != int(annual_ctc_inr):
            raise DjangoValidationError(
                f"CTC breakup sum (INR {total:,}) must equal annual_ctc_inr (INR {annual_ctc_inr:,})."  # noqa: E501
            )
        return cleaned

    basic = round(annual_ctc_inr * 0.40)
    hra = round(annual_ctc_inr * 0.20)
    pf_employer = round(annual_ctc_inr * 0.06)
    performance_bonus = round(annual_ctc_inr * 0.10)
    special_allowance = int(annual_ctc_inr) - (basic + hra + pf_employer + performance_bonus)
    return {
        "basic_salary_inr": basic,
        "hra_inr": hra,
        "employer_pf_inr": pf_employer,
        "performance_bonus_inr": performance_bonus,
        "special_allowance_inr": special_allowance,
    }


@transaction.atomic
def create_offer_draft(
    *,
    company: Company,
    application: Application,
    created_by: User,
    designation: str,
    work_location: str,
    joining_date: date,
    annual_ctc_inr: int,
    ctc_breakup: dict[str, int] | None = None,
    probation_months: int = 6,
    validity_days: int | None = None,
    terms_and_conditions: str = "",
    template_id=None,
    request=None,
) -> OfferLetter:
    """Create a tenant-scoped Draft offer letter with encrypted annual INR CTC breakup."""
    if application.company_id != company.id:
        raise DjangoValidationError("Application does not belong to this company.")

    template = None
    if template_id:
        template = OfferTemplate.objects.filter(id=template_id, company=company).first()
        if template is None:
            raise DjangoValidationError("Offer template does not belong to this company.")
    if template is None:
        template = ensure_default_offer_template(company, created_by=created_by)

    resolved_validity = (
        int(validity_days)
        if validity_days is not None
        else int(getattr(getattr(company, "settings", None), "offer_validity_days", 7) or 7)
    )
    resolved_terms = (terms_and_conditions or "").strip() or template.terms_and_conditions
    normalized_breakup = normalize_ctc_breakup(int(annual_ctc_inr), ctc_breakup)

    rendered = render_offer_letter_pdf(
        company_name=company.name,
        candidate_name=application.candidate.full_name,
        designation=designation.strip() or application.job.title,
        work_location=work_location.strip() or application.job.location,
        joining_date_str=joining_date.isoformat(),
        probation_months=int(probation_months),
        validity_days=resolved_validity,
        annual_ctc_inr=int(annual_ctc_inr),
        ctc_breakup=normalized_breakup,
        terms_and_conditions=resolved_terms,
        template_html=template.html_body,
    )

    offer = OfferLetter(
        company=company,
        application=application,
        candidate=application.candidate,
        job=application.job,
        template=template,
        created_by=created_by,
        status=OfferStatus.DRAFT,
        designation=designation.strip() or application.job.title,
        work_location=work_location.strip() or application.job.location,
        joining_date=joining_date,
        probation_months=int(probation_months),
        validity_days=resolved_validity,
        annual_ctc_inr=int(annual_ctc_inr),
        terms_and_conditions=resolved_terms,
        rendered_html=rendered.html_body,
        pdf_render_mode=rendered.render_mode,
    )
    offer.set_ctc_breakup(normalized_breakup)
    offer.full_clean()
    offer.save()

    record_audit_event(
        company=company,
        actor_user=created_by,
        action="offer.created",
        module="offers",
        target_type="OfferLetter",
        target_id=str(offer.id),
        metadata={"application_id": str(application.id), "validity_days": resolved_validity},
        request=request,
    )
    return offer


@transaction.atomic
def submit_offer_for_approval(*, offer: OfferLetter, actor: User, request=None) -> OfferLetter:
    """Move a Draft offer to Pending HR Manager Approval."""
    if offer.company_id != actor.company_id:
        raise DjangoValidationError("Cross-company offer transition denied.")
    if offer.status != OfferStatus.DRAFT:
        raise DjangoValidationError("Only draft offers can be submitted for HR Manager approval.")
    offer.status = OfferStatus.PENDING_APPROVAL
    offer.save(update_fields=["status", "updated_at"])
    record_audit_event(
        company=offer.company,
        actor_user=actor,
        action="offer.submitted_for_approval",
        module="offers",
        target_type="OfferLetter",
        target_id=str(offer.id),
        request=request,
    )
    return offer


@transaction.atomic
def approve_and_optionally_send_offer(
    *,
    offer: OfferLetter,
    approver: User,
    send_immediately: bool = True,
    request=None,
) -> OfferLetter:
    """HR Manager approves offer, generates WeasyPrint/fallback PDF, and optionally sends."""
    if offer.company_id != approver.company_id:
        raise DjangoValidationError("Cross-company offer approval denied.")
    if offer.status not in {OfferStatus.DRAFT, OfferStatus.PENDING_APPROVAL}:
        raise DjangoValidationError("Only draft or pending-approval offers can be approved.")

    breakup = offer.get_ctc_breakup() or normalize_ctc_breakup(offer.annual_ctc_inr)
    rendered = render_offer_letter_pdf(
        company_name=offer.company.name,
        candidate_name=offer.candidate.full_name,
        designation=offer.designation,
        work_location=offer.work_location,
        joining_date_str=offer.joining_date.isoformat(),
        probation_months=offer.probation_months,
        validity_days=offer.validity_days,
        annual_ctc_inr=offer.annual_ctc_inr,
        ctc_breakup=breakup,
        terms_and_conditions=offer.terms_and_conditions,
        template_html=offer.template.html_body if offer.template else "",
    )
    rel_path, _ = store_tenant_private_bytes(
        company_id=str(offer.company_id),
        subdir="offers",
        record_id=str(offer.id),
        ext=".pdf",
        raw_bytes=rendered.pdf_bytes,
    )
    import hashlib

    now = timezone.now()
    offer.rendered_html = rendered.html_body
    offer.pdf_file_path = rel_path
    offer.pdf_render_mode = rendered.render_mode
    offer.pdf_sha256 = hashlib.sha256(rendered.pdf_bytes).hexdigest()
    offer.approved_by = approver
    offer.approved_at = now
    offer.status = OfferStatus.APPROVED
    offer.save(
        update_fields=[
            "rendered_html",
            "pdf_file_path",
            "pdf_render_mode",
            "pdf_sha256",
            "approved_by",
            "approved_at",
            "status",
            "updated_at",
        ]
    )
    record_audit_event(
        company=offer.company,
        actor_user=approver,
        action="offer.approved",
        module="offers",
        target_type="OfferLetter",
        target_id=str(offer.id),
        metadata={"pdf_render_mode": rendered.render_mode},
        request=request,
    )

    if send_immediately:
        return send_approved_offer(offer=offer, actor=approver, request=request)
    return offer


@transaction.atomic
def send_approved_offer(*, offer: OfferLetter, actor: User, request=None) -> OfferLetter:
    """Send an HR-Manager-approved offer to Candidate Portal and move status to Offer sent."""
    if offer.company_id != actor.company_id:
        raise DjangoValidationError("Cross-company offer dispatch denied.")
    if offer.approved_at is None or offer.status not in {OfferStatus.APPROVED}:
        raise DjangoValidationError(
            "Offer must be approved by an authorized HR Manager before sending to candidate."
        )

    now = timezone.now()
    offer.status = OfferStatus.SENT
    offer.sent_at = now
    offer.expires_at = now + timedelta(days=int(offer.validity_days))
    offer.save(update_fields=["status", "sent_at", "expires_at", "updated_at"])

    transition_application_status(
        application=offer.application,
        to_status=ApplicationStatus.OFFER_SENT,
        actor=actor,
        reason=f"Approved offer sent ({offer.designation}, valid {offer.validity_days} days)",
        request=request,
    )
    record_audit_event(
        company=offer.company,
        actor_user=actor,
        action="offer.sent",
        module="offers",
        target_type="OfferLetter",
        target_id=str(offer.id),
        metadata={"expires_at": offer.expires_at.isoformat()},
        request=request,
    )
    transaction.on_commit(
        lambda: send_offer_notification_task.delay(
            company_id=str(offer.company_id),
            offer_id=str(offer.id),
            event_type="offer_sent",
        )
    )
    return offer


@transaction.atomic
def request_offer_acceptance_otp(
    *,
    offer: OfferLetter,
    candidate_user: User,
    action_intended: str = OfferOTPChallenge.IntendedAction.ACCEPT,
    request=None,
) -> OfferOTPChallenge:
    """Issue a hashed, single-use, 10-minute email OTP for Offer Accept or Decline."""
    if offer.company_id != candidate_user.company_id:
        raise DjangoValidationError("Cross-company OTP request denied.")
    if offer.status != OfferStatus.SENT:
        raise DjangoValidationError("OTP verification is only active for sent offers.")

    now = timezone.now()
    if offer.expires_at and now > offer.expires_at:
        offer.status = OfferStatus.EXPIRED
        offer.save(update_fields=["status", "updated_at"])
        raise DjangoValidationError("This offer has expired and can no longer be accepted.")

    OfferOTPChallenge.objects.filter(
        company=offer.company,
        offer=offer,
        consumed_at__isnull=True,
    ).update(consumed_at=now)

    otp_code = f"{secrets.randbelow(1_000_000):06d}"
    challenge = OfferOTPChallenge.objects.create(
        company=offer.company,
        offer=offer,
        candidate_user=candidate_user,
        email=offer.candidate.email,
        action_intended=action_intended,
        otp_hash="",
        expires_at=now + timedelta(seconds=OFFER_OTP_TTL_SECONDS),
    )
    challenge.otp_hash = hash_otp(otp_code, str(challenge.id))
    challenge.save(update_fields=["otp_hash"])

    dispatch_message(
        company=offer.company,
        channel="email",
        recipient=offer.candidate.email,
        subject=f"Offer Verification OTP — {offer.designation} ({offer.company.name})",
        body=(
            f"Your one-time verification code to {action_intended} your offer is {otp_code}. "
            "It expires in 10 minutes."
        ),
        template_code="offer_acceptance_otp",
        idempotency_key=f"offer-otp:{challenge.id}",
        metadata={"otp": otp_code, "offer_id": str(offer.id), "action": action_intended},
        is_sensitive_otp=True,
    )
    record_audit_event(
        company=offer.company,
        actor_user=candidate_user,
        action="offer.otp_requested",
        module="offers",
        target_type="OfferLetter",
        target_id=str(offer.id),
        request=request,
    )
    return challenge


def suggest_next_best_candidates(
    *,
    company: Company,
    job: Job,
    exclude_candidate_id=None,
    limit: int = 3,
) -> list[dict]:
    """Suggest ranked replacement candidates for the same job when offer declined or not joined."""
    excluded_statuses = {
        ApplicationStatus.NOT_QUALIFIED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.OFFER_DECLINED,
        ApplicationStatus.NO_SHOW,
        ApplicationStatus.JOINED,
    }
    candidates_qs = (
        Application.objects.filter(company=company, job=job)
        .exclude(status__in=excluded_statuses)
        .select_related("candidate")
    )
    if exclude_candidate_id:
        candidates_qs = candidates_qs.exclude(candidate_id=exclude_candidate_id)

    ranked: list[dict] = []
    for app in candidates_qs:
        hcr = HireConfidenceReport.objects.filter(company=company, application=app).order_by(
            "-created_at"
        ).first()
        sc = InterviewScorecard.objects.filter(
            company=company, interview__application=app
        ).order_by("-created_at").first()
        sr = getattr(app, "screening_result", None)
        score = (
            float(hcr.confidence_score)
            if hcr
            else (
                float(sc.weighted_total_score)
                if sc
                else (float(sr.match_score) if sr else 0.0)
            )
        )
        ranked.append(
            {
                "application_id": str(app.id),
                "candidate_id": str(app.candidate_id),
                "candidate_name": app.candidate.full_name,
                "status": app.status,
                "score": round(score, 2),
                "reason": (
                    hcr.recommendation
                    if hcr
                    else (sr.reason_summary if sr else "Active pipeline candidate")
                ),
            }
        )
    ranked.sort(key=lambda r: r["score"], reverse=True)
    return ranked[:limit]


@transaction.atomic
def respond_to_offer_with_otp(
    *,
    offer: OfferLetter,
    candidate_user: User,
    action: str,
    otp_code: str,
    decline_reason: str = "",
    request=None,
) -> tuple[OfferLetter, list[dict]]:
    """Verify hashed OTP and accept or decline an offer, capturing acceptance IP & time."""
    if offer.company_id != candidate_user.company_id:
        raise DjangoValidationError("Cross-company offer response denied.")
    if offer.status != OfferStatus.SENT:
        raise DjangoValidationError("Only sent offers can be accepted or declined.")
    if action not in {"accept", "decline"}:
        raise DjangoValidationError("Action must be 'accept' or 'decline'.")
    if action == "decline" and not (decline_reason or "").strip():
        raise DjangoValidationError("A written reason is required when declining an offer.")

    now = timezone.now()
    if offer.expires_at and now > offer.expires_at:
        offer.status = OfferStatus.EXPIRED
        offer.save(update_fields=["status", "updated_at"])
        raise DjangoValidationError("This offer has expired and can no longer be accepted.")

    challenge = (
        OfferOTPChallenge.objects.select_for_update()
        .filter(
            company=offer.company,
            offer=offer,
            candidate_user=candidate_user,
            consumed_at__isnull=True,
        )
        .order_by("-created_at")
        .first()
    )
    if challenge is None or challenge.expires_at < now:
        raise DjangoValidationError(
            "No active OTP challenge found. Request a new verification OTP."
        )
    if challenge.attempt_count >= challenge.max_attempts:
        raise DjangoValidationError("Maximum OTP attempts exceeded. Request a new code.")

    if not verify_otp_hash(otp_code.strip(), str(challenge.id), challenge.otp_hash):
        challenge.attempt_count += 1
        challenge.save(update_fields=["attempt_count", "updated_at"])
        raise DjangoValidationError("Invalid verification OTP code.")

    challenge.consumed_at = now
    challenge.save(update_fields=["consumed_at", "updated_at"])

    client_ip = _client_ip(request) or "127.0.0.1"
    suggestions: list[dict] = []

    if action == "accept":
        offer.status = OfferStatus.ACCEPTED
        offer.responded_at = now
        offer.accepted_at = now
        offer.accepted_ip = client_ip
        offer.save(
            update_fields=[
                "status",
                "responded_at",
                "accepted_at",
                "accepted_ip",
                "updated_at",
            ]
        )
        transition_application_status(
            application=offer.application,
            to_status=ApplicationStatus.OFFER_ACCEPTED,
            actor=candidate_user,
            reason=f"Candidate accepted offer with email OTP from IP {client_ip}",
            request=request,
        )
        for doc_type in ONBOARDING_DOC_ORDER:
            OnboardingDocument.objects.get_or_create(
                company=offer.company,
                offer=offer,
                doc_type=doc_type,
                defaults={
                    "application": offer.application,
                    "candidate": offer.candidate,
                },
            )
        OnboardingRecord.objects.get_or_create(
            company=offer.company,
            application=offer.application,
            defaults={
                "candidate": offer.candidate,
                "offer": offer,
                "expected_joining_date": offer.joining_date,
            },
        )
        Notification.objects.create(
            company=offer.company,
            portal_scope=PortalType.STAFF,
            title=f"Offer Accepted: {offer.candidate.full_name}",
            message=f"{offer.candidate.full_name} accepted {offer.designation} via email OTP.",
        )
        record_audit_event(
            company=offer.company,
            actor_user=candidate_user,
            action="offer.accepted",
            module="offers",
            target_type="OfferLetter",
            target_id=str(offer.id),
            metadata={"accepted_ip": client_ip, "accepted_at": now.isoformat()},
            request=request,
        )
    else:
        clean_reason = decline_reason.strip()
        offer.status = OfferStatus.DECLINED
        offer.responded_at = now
        offer.decline_reason = clean_reason
        offer.save(update_fields=["status", "responded_at", "decline_reason", "updated_at"])
        transition_application_status(
            application=offer.application,
            to_status=ApplicationStatus.OFFER_DECLINED,
            actor=candidate_user,
            reason=f"Offer declined: {clean_reason}",
            request=request,
        )
        suggestions = suggest_next_best_candidates(
            company=offer.company,
            job=offer.job,
            exclude_candidate_id=offer.candidate_id,
        )
        top_hint = (
            f" Suggested next candidate: {suggestions[0]['candidate_name']} ({suggestions[0]['score']}%)."  # noqa: E501
            if suggestions
            else ""
        )
        Notification.objects.create(
            company=offer.company,
            portal_scope=PortalType.STAFF,
            title=f"Offer Declined: {offer.candidate.full_name}",
            message=f"{offer.candidate.full_name} declined {offer.designation}: {clean_reason}.{top_hint}",  # noqa: E501
        )
        record_audit_event(
            company=offer.company,
            actor_user=candidate_user,
            action="offer.declined",
            module="offers",
            target_type="OfferLetter",
            target_id=str(offer.id),
            reason=clean_reason,
            metadata={"next_candidates": suggestions[:1]},
            request=request,
        )

    return offer, suggestions


def _detect_onboarding_magic(raw_bytes: bytes) -> str | None:
    if raw_bytes.startswith(b"%PDF-"):
        return ".pdf"
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    return None


@transaction.atomic
def upload_onboarding_document_file(
    *,
    doc: OnboardingDocument,
    candidate_user: User,
    uploaded_file,
    sensitive_reference: str = "",
    request=None,
) -> OnboardingDocument:
    """Validate and store a candidate onboarding document (initial upload or re-upload)."""
    if doc.company_id != candidate_user.company_id:
        raise DjangoValidationError("Cross-company onboarding upload denied.")
    if doc.status == OnboardingDocStatus.VERIFIED:
        raise DjangoValidationError("Verified documents cannot be overwritten.")

    raw_bytes = uploaded_file.read()
    if not raw_bytes or len(raw_bytes) > MAX_ONBOARDING_DOC_BYTES:
        raise DjangoValidationError("Document file must be non-empty and under 10 MB.")

    filename = getattr(uploaded_file, "name", "document.pdf")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_ONBOARDING_EXTS:
        raise DjangoValidationError("Supported document formats are PDF, PNG, and JPG/JPEG.")

    detected = _detect_onboarding_magic(raw_bytes)
    expected_family = ".jpg" if ext == ".jpeg" else ext
    if detected != expected_family:
        raise DjangoValidationError(
            "File signature does not match declared file extension (.pdf / .png / .jpg)."
        )

    import hashlib

    was_rejected = doc.status == OnboardingDocStatus.REJECTED
    rel_path, storage_mode = store_tenant_private_bytes(
        company_id=str(doc.company_id),
        subdir="onboarding",
        record_id=str(doc.id),
        ext=ext,
        raw_bytes=raw_bytes,
    )
    doc.file_path = rel_path
    doc.original_filename = Path(filename).name[:255]
    doc.content_type = ALLOWED_ONBOARDING_EXTS[ext][0]
    doc.size_bytes = len(raw_bytes)
    doc.sha256 = hashlib.sha256(raw_bytes).hexdigest()
    doc.storage_mode = storage_mode
    doc.status = OnboardingDocStatus.UPLOADED
    doc.verification_reason = ""
    doc.uploaded_at = timezone.now()
    if was_rejected:
        doc.reupload_count += 1
    if (sensitive_reference or "").strip():
        doc.set_sensitive_reference(sensitive_reference)
    doc.save()

    record_audit_event(
        company=doc.company,
        actor_user=candidate_user,
        action="onboarding.document_uploaded",
        module="onboarding",
        target_type="OnboardingDocument",
        target_id=str(doc.id),
        metadata={"doc_type": doc.doc_type, "reupload_count": doc.reupload_count},
        request=request,
    )
    return doc


@transaction.atomic
def review_onboarding_document(
    *,
    doc: OnboardingDocument,
    reviewer: User,
    decision: str,
    reason: str = "",
    request=None,
) -> OnboardingDocument:
    """HR marks a candidate onboarding document Verified or Rejected (with mandatory reason)."""
    if doc.company_id != reviewer.company_id:
        raise DjangoValidationError("Cross-company document verification denied.")
    if decision not in {OnboardingDocStatus.VERIFIED, OnboardingDocStatus.REJECTED}:
        raise DjangoValidationError("Decision must be 'verified' or 'rejected'.")
    if doc.status == OnboardingDocStatus.PENDING_UPLOAD:
        raise DjangoValidationError("Candidate must upload this document before HR verification.")
    clean_reason = (reason or "").strip()
    if decision == OnboardingDocStatus.REJECTED and not clean_reason:
        raise DjangoValidationError("A written rejection reason is mandatory so candidate can re-upload.")  # noqa: E501

    doc.status = decision
    doc.verification_reason = clean_reason
    doc.verified_by = reviewer
    doc.verified_at = timezone.now()
    doc.save(
        update_fields=[
            "status",
            "verification_reason",
            "verified_by",
            "verified_at",
            "updated_at",
        ]
    )
    if decision == OnboardingDocStatus.REJECTED and doc.candidate.email:
        dispatch_message(
            company=doc.company,
            channel="email",
            recipient=doc.candidate.email,
            subject=f"Action Required: Re-upload {doc.get_doc_type_display()}",
            body=f"Your document ({doc.get_doc_type_display()}) was rejected: {clean_reason}. Please re-upload in the Candidate Portal.",  # noqa: E501
            template_code="onboarding_doc_rejected",
            idempotency_key=f"onb-rej:{doc.id}:{doc.verified_at.isoformat()}",
        )
    record_audit_event(
        company=doc.company,
        actor_user=reviewer,
        action=f"onboarding.document_{decision}",
        module="onboarding",
        target_type="OnboardingDocument",
        target_id=str(doc.id),
        reason=clean_reason,
        metadata={"doc_type": doc.doc_type},
        request=request,
    )
    return doc


@transaction.atomic
def confirm_joining_outcome(
    *,
    onboarding: OnboardingRecord,
    actor: User,
    joining_status: str,
    notes: str = "",
    request=None,
) -> tuple[OnboardingRecord, list[dict]]:
    """Confirm candidate Joined or Not Joined (returns suggested replacements if not joined)."""
    if onboarding.company_id != actor.company_id:
        raise DjangoValidationError("Cross-company onboarding confirmation denied.")
    if joining_status not in {
        OnboardingRecord.JoiningStatus.JOINED,
        OnboardingRecord.JoiningStatus.NOT_JOINED,
    }:
        raise DjangoValidationError("joining_status must be 'joined' or 'not_joined'.")

    now = timezone.now()
    suggestions: list[dict] = []

    if joining_status == OnboardingRecord.JoiningStatus.JOINED:
        onboarding.joining_status = OnboardingRecord.JoiningStatus.JOINED
        onboarding.joined_at = now
        onboarding.confirmed_by = actor
        onboarding.notes = notes.strip()
        onboarding.save(
            update_fields=["joining_status", "joined_at", "confirmed_by", "notes", "updated_at"]
        )
        transition_application_status(
            application=onboarding.application,
            to_status=ApplicationStatus.JOINED,
            actor=actor,
            reason=notes.strip() or "Candidate joined as scheduled.",
            request=request,
        )
    else:
        clean_notes = notes.strip() or "Candidate did not join on scheduled date."
        suggestions = suggest_next_best_candidates(
            company=onboarding.company,
            job=onboarding.application.job,
            exclude_candidate_id=onboarding.candidate_id,
        )
        onboarding.joining_status = OnboardingRecord.JoiningStatus.NOT_JOINED
        onboarding.confirmed_by = actor
        onboarding.notes = clean_notes
        if suggestions:
            onboarding.next_best_candidate_id = suggestions[0]["candidate_id"]
        onboarding.save(
            update_fields=[
                "joining_status",
                "confirmed_by",
                "notes",
                "next_best_candidate_id",
                "updated_at",
            ]
        )
        transition_application_status(
            application=onboarding.application,
            to_status=ApplicationStatus.NO_SHOW,
            actor=actor,
            reason=clean_notes,
            request=request,
        )
        if suggestions:
            Notification.objects.create(
                company=onboarding.company,
                portal_scope=PortalType.STAFF,
                title=f"Candidate Not Joined — Next Suggestion: {suggestions[0]['candidate_name']}",  # noqa: E501
                message=(
                    f"{onboarding.candidate.full_name} did not join {onboarding.application.job.title}. "  # noqa: E501
                    f"Recommended backup: {suggestions[0]['candidate_name']} ({suggestions[0]['score']}%)."  # noqa: E501
                ),
            )

    record_audit_event(
        company=onboarding.company,
        actor_user=actor,
        action=f"onboarding.{joining_status}",
        module="onboarding",
        target_type="OnboardingRecord",
        target_id=str(onboarding.id),
        reason=notes.strip(),
        request=request,
    )
    return onboarding, suggestions


def issue_offer_pdf_download_token(*, offer: OfferLetter, user: User) -> str:
    return issue_scoped_download_token(
        salt="crm-offer-pdf",
        company_id=str(offer.company_id),
        record_id=str(offer.id),
        user_id=str(user.id),
    )


def verify_offer_pdf_download_token(*, token: str, offer: OfferLetter, user: User) -> bool:
    return verify_scoped_download_token(
        token,
        salt="crm-offer-pdf",
        company_id=str(offer.company_id),
        record_id=str(offer.id),
        user_id=str(user.id),
    )


def read_offer_pdf_bytes(*, offer: OfferLetter) -> bytes:
    if not offer.pdf_file_path:
        raise FileNotFoundError("Offer PDF has not been generated yet.")
    return read_tenant_private_bytes(
        company_id=str(offer.company_id),
        subdir="offers",
        relative_path=offer.pdf_file_path,
    )


def issue_onboarding_doc_download_token(*, doc: OnboardingDocument, user: User) -> str:
    return issue_scoped_download_token(
        salt="crm-onboarding-doc",
        company_id=str(doc.company_id),
        record_id=str(doc.id),
        user_id=str(user.id),
    )


def verify_onboarding_doc_download_token(
    *, token: str, doc: OnboardingDocument, user: User
) -> bool:
    return verify_scoped_download_token(
        token,
        salt="crm-onboarding-doc",
        company_id=str(doc.company_id),
        record_id=str(doc.id),
        user_id=str(user.id),
    )


def read_onboarding_doc_bytes(*, doc: OnboardingDocument) -> bytes:
    if not doc.file_path:
        raise FileNotFoundError("Onboarding document file not uploaded yet.")
    return read_tenant_private_bytes(
        company_id=str(doc.company_id),
        subdir="onboarding",
        relative_path=doc.file_path,
    )
