"""Multi-language Web & WhatsApp chatbot orchestration + HMAC webhook processing."""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction

from apps.accounts.models import ConsentRecord, PortalType, User
from apps.ai_gateway.service import get_ai_gateway
from apps.candidates.models import Candidate, CandidateSkill, TalentPoolEntry
from apps.candidates.screening_service import run_application_screening
from apps.chatbot.localization import get_localized_text
from apps.chatbot.models import (
    ChatbotChannel,
    ChatbotLanguage,
    ChatbotMessage,
    ChatbotSession,
    ChatbotState,
    WhatsAppWebhookEvent,
)
from apps.core.crypto import (
    compute_email_hmac,
    compute_phone_hmac,
    decrypt_pii,
    encrypt_pii,
    mask_email,
    normalize_email,
    normalize_indian_phone,
)
from apps.core.messaging import dispatch_message
from apps.core.whatsapp_policy import has_inbound_whatsapp_conversation
from apps.jobs.models import Application, Job, JobStatus
from apps.jobs.services import DuplicateJobApplicationError, submit_application
from apps.tenants.models import Company, Notification
from apps.tenants.services import record_audit_event

INTAKE_STEPS: tuple[str, ...] = (
    ChatbotState.COLLECT_IDENTITY,
    ChatbotState.COLLECT_EDUCATION,
    ChatbotState.COLLECT_EXPERIENCE,
    ChatbotState.COLLECT_ROLE,
    ChatbotState.COLLECT_SKILLS,
    ChatbotState.COLLECT_PROJECTS,
    ChatbotState.COLLECT_EXPECTED_SALARY,
    ChatbotState.COLLECT_NOTICE_PERIOD,
    ChatbotState.COLLECT_AVAILABILITY,
    ChatbotState.COLLECT_CV,
)

HANDOFF_KEYWORDS = ("recruiter", "human", "agent", "person", "support", "மனிதர்", "रिक्रूटर")
STATUS_KEYWORDS = ("status", "check status", "track", "நிலை", "स्टेटस", "स्थिति")
SLOT_KEYWORDS = ("slot", "schedule", "book slot", "நேரம்", "स्लॉट", "बुक")


def _parse_experience_years(raw: str) -> float:
    cleaned = (raw or "").strip().lower()
    if any(w in cleaned for w in ("fresher", "none", "nil")):
        return 0.0
    m = re.search(r"(\d+(?:\.\d+)?)", cleaned)
    if not m:
        return 0.0
    return round(max(0.0, min(50.0, float(m.group(1)))), 1)


def _parse_salary_inr(raw: str) -> int:
    cleaned = (raw or "").replace(",", "").strip().lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*(lpa|lac|lakh|lakhs|cr|crore)?", cleaned)
    if not m:
        return 0
    num = float(m.group(1))
    unit = (m.group(2) or "").lower()
    if unit in {"lpa", "lac", "lakh", "lakhs"} or (not unit and 0 < num < 200):
        return int(num * 100000)
    if unit in {"cr", "crore"}:
        return int(num * 10000000)
    return int(num)


def _parse_notice_days(raw: str) -> int:
    cleaned = (raw or "").strip().lower()
    if any(w in cleaned for w in ("immediate", "now")) or re.search(r"\b0\s*days?\b", cleaned):
        return 0
    m = re.search(r"(\d+)", cleaned)
    if not m:
        return 30
    val = int(m.group(1))
    if "month" in cleaned and val <= 12:
        return min(365, val * 30)
    return max(0, min(365, val))


def _detect_intent(
    text: str,
    explicit_intent: str | None,
    *,
    in_intake: bool = False,
) -> str:
    if explicit_intent:
        return explicit_intent
    low = (text or "").strip().lower()
    if in_intake:
        if any(
            phrase in low
            for phrase in (
                "talk to recruiter",
                "human agent",
                "speak to human",
                "talk to human",
                "speak to recruiter",
                "मனிதர்",
                "रिक्रूटर",
            )
        ):
            return "handoff"
        if any(phrase in low for phrase in ("check status", "check my status", "application status", "ஸ்டேட்டஸ்", "நிலை", "स्टेटस", "स्थिति")):  # noqa: E501
            return "status_check"
        if any(phrase in low for phrase in ("book slot", "book my slot", "interview slot", "स्लॉट", "நேரம்")):  # noqa: E501
            return "slot_booking"
        return "message"
    if any(kw in low for kw in HANDOFF_KEYWORDS):
        return "handoff"
    if any(kw in low for kw in STATUS_KEYWORDS):
        return "status_check"
    if any(kw in low for kw in SLOT_KEYWORDS):
        return "slot_booking"
    if low in {"apply", "start", "start application", "intake", "apply now"}:
        return "start_intake"
    if "?" in low or low.startswith(("what", "how", "where", "who", "when", "tell me", "salary")):
        return "faq"
    return "message"


def _sync_candidate_and_application(
    session: ChatbotSession,
    *,
    cv_file=None,
    actor_user: User | None = None,
) -> tuple[Candidate, Application | None, Any | None]:
    """Persist all 9 chatbot-collected profile fields + DPDP consent + Application/TalentPool."""
    data = session.collected_data_json or {}
    company = session.company
    raw_enc_email = data.get("email_encrypted") or ""
    email = (
        normalize_email(decrypt_pii(raw_enc_email))
        if raw_enc_email
        else normalize_email(data.get("email") or "")
    )
    full_name = (data.get("full_name") or "Chatbot Applicant").strip()[:160]
    raw_phone = (data.get("phone") or "").strip()
    normalized_phone = normalize_indian_phone(raw_phone) if raw_phone else ""
    consent_ok = bool(data.get("consent_accepted", False))
    source_code = "whatsapp" if session.channel == ChatbotChannel.WHATSAPP else "career_page"

    # PR1-002: Never auto-select an arbitrary open job when session.job is None.
    job = session.job
    if job is not None and (job.company_id != company.id or job.status != JobStatus.OPEN):
        job = None

    application: Application | None = None
    screening_result = None

    if job is not None:
        try:
            application = submit_application(
                job=job,
                full_name=full_name,
                email=email,
                phone=normalized_phone,
                source_code=source_code,
                consent_accepted=consent_ok,
                cv_file=cv_file,
                notes=f"Chatbot intake ({session.language.upper()}): Role={data.get('role', '')}",
                actor_user=actor_user,
                require_open_job=True,
            )
            candidate = application.candidate
        except DuplicateJobApplicationError as dup:
            application = dup.existing_application
            candidate = dup.candidate
            if cv_file is not None and not application.cv_file_path:
                # Attach CV cleanly onto existing application if missing
                from apps.core.storage import store_cv_bytes

                stored = store_cv_bytes(
                    company_id=str(company.id),
                    application_id=str(application.id),
                    filename=getattr(cv_file, "name", "chatbot_cv.pdf"),
                    content_type=getattr(cv_file, "content_type", ""),
                    raw_bytes=cv_file.read(),
                )
                application.cv_file_path = stored.relative_path
                application.cv_original_filename = stored.original_filename
                application.cv_content_type = stored.content_type
                application.cv_size_bytes = stored.size_bytes
                application.cv_sha256 = stored.sha256
                application.save(
                    update_fields=[
                        "cv_file_path",
                        "cv_original_filename",
                        "cv_content_type",
                        "cv_size_bytes",
                        "cv_sha256",
                        "updated_at",
                    ]
                )
    else:
        phone_hmac = compute_phone_hmac(str(company.id), normalized_phone) if normalized_phone else ""  # noqa: E501
        candidate = Candidate.find_by_email(company, email) or (
            Candidate.objects.filter(company=company, phone_hmac=phone_hmac).first()
            if phone_hmac
            else None
        )
        if candidate is None:
            candidate = Candidate(
                company=company,
                full_name=full_name,
                email=email,
                primary_source_code=source_code,
                is_talent_pool=True,
            )
            if normalized_phone:
                candidate.set_phone(normalized_phone)
            candidate.full_clean()
            candidate.save()
        elif not candidate.is_talent_pool:
            candidate.is_talent_pool = True
            candidate.save(update_fields=["is_talent_pool", "updated_at"])

        TalentPoolEntry.objects.get_or_create(
            company=company,
            candidate=candidate,
            category="General Bench",
            defaults={
                "is_active": True,
                "notes": "General talent pool intake via chatbot (no explicit job selected).",
            },
        )

    # Apply all 9 chatbot-collected profile details onto Candidate
    candidate.highest_qualification = (
        str(data.get("education") or candidate.highest_qualification)[:200]
    )
    if data.get("experience_years") is not None:
        candidate.total_experience_years = float(data["experience_years"])
    candidate.current_role = str(data.get("role") or candidate.current_role)[:160]
    if data.get("projects"):
        existing_projs = list(candidate.projects_json or [])
        proj_str = str(data["projects"])[:200]
        if proj_str not in existing_projs:
            existing_projs.insert(0, proj_str)
        candidate.projects_json = existing_projs[:15]
    if data.get("expected_salary_inr") is not None:
        candidate.expected_ctc_inr = int(data["expected_salary_inr"])
    if data.get("notice_period_days") is not None:
        candidate.notice_period_days = int(data["notice_period_days"])
    if data.get("availability"):
        candidate.availability = str(data["availability"])[:160]
    summary_parts = [
        f"Role: {candidate.current_role}" if candidate.current_role else "",
        f"Education: {candidate.highest_qualification}"
        if candidate.highest_qualification
        else "",
        f"Experience: {candidate.total_experience_years} years",
        f"Skills: {', '.join(data.get('skills') or [])}" if data.get("skills") else "",
        f"Projects: {data['projects']}" if data.get("projects") else "",
        f"Availability: {candidate.availability}" if candidate.availability else "",
    ]
    generated_summary = " | ".join(p for p in summary_parts if p)[:2000]
    if generated_summary:
        candidate.summary = generated_summary
    candidate.save()

    for skill_tok in data.get("skills") or []:
        clean_sk = str(skill_tok).strip()[:80]
        if not clean_sk:
            continue
        CandidateSkill.objects.update_or_create(
            candidate=candidate,
            normalized_name=clean_sk.lower(),
            defaults={
                "company": company,
                "name": clean_sk,
                "source": "chatbot",
            },
        )

    if consent_ok and candidate.portal_user_id:
        ConsentRecord.objects.create(
            company=company,
            user=candidate.portal_user,
            consent_type=ConsentRecord.ConsentType.DATA_USE,
            accepted=True,
        )

    if application is not None:
        try:
            screening_result = run_application_screening(application=application)
        except Exception:  # noqa: BLE001
            screening_result = None

    session.candidate = candidate
    session.application = application
    session.save()

    return candidate, application, screening_result


@transaction.atomic
def create_chatbot_session(
    *,
    company: Company,
    channel: str = ChatbotChannel.WEB,
    language: str = ChatbotLanguage.ENGLISH,
    job: Job | None = None,
    user: User | None = None,
    external_user_ref: str = "",
) -> ChatbotSession:
    """Start a tenant-isolated Web or WhatsApp chatbot session with localized greeting."""
    lang = language if language in ChatbotLanguage.values else ChatbotLanguage.ENGLISH
    collected: dict[str, Any] = {}
    verified = False
    cand: Candidate | None = None
    ext_ref = external_user_ref

    if user is not None and user.portal_type == PortalType.CANDIDATE and user.company_id == company.id:  # noqa: E501
        ext_ref = str(user.id)
        verified = True
        cand = Candidate.find_by_email(company, user.email)
        norm_email = normalize_email(user.email)
        collected.update(
            {
                "full_name": user.full_name,
                "email_encrypted": encrypt_pii(norm_email),
                "email_hmac": compute_email_hmac(str(company.id), norm_email),
                "email_masked": mask_email(norm_email),
                "phone": user.get_phone_decrypted() or "",
                "consent_accepted": True,
            }
        )

    session = ChatbotSession.objects.create(
        company=company,
        job=job,
        candidate=cand,
        channel=channel,
        language=lang,
        external_user_ref=ext_ref,
        identity_verified=verified,
        state=ChatbotState.GREETING,
        collected_data_json=collected,
    )
    greeting = get_localized_text(lang, "greeting", company_name=company.name)
    ChatbotMessage.objects.create(
        company=company,
        session=session,
        sender=ChatbotMessage.Sender.BOT,
        language=lang,
        intent="greeting",
        text=greeting,
    )
    return session


@transaction.atomic
def process_chatbot_turn(
    *,
    session: ChatbotSession,
    text: str = "",
    language: str | None = None,
    intent: str | None = None,
    cv_file=None,
    identity_payload: dict[str, Any] | None = None,
    external_message_id: str = "",
    actor_user: User | None = None,
) -> dict[str, Any]:
    """Process one user turn in Web/WhatsApp chatbot supporting EN/TA/HI + 9 intake fields."""
    # Acquire row lock under active transaction and sync the caller's instance in place.
    ChatbotSession.objects.select_for_update().filter(pk=session.pk).values_list(
        "pk", flat=True
    ).first()
    session.refresh_from_db()
    company = session.company
    if language and language in ChatbotLanguage.values and language != session.language:
        session.language = language
        session.save(update_fields=["language", "updated_at"])
        if not (text or "").strip() and not cv_file and not identity_payload and not intent:
            reply_txt = get_localized_text(session.language, "language_changed")
            bot_msg = ChatbotMessage.objects.create(
                company=company,
                session=session,
                sender=ChatbotMessage.Sender.BOT,
                language=session.language,
                intent="language_switch",
                text=reply_txt,
            )
            return {
                "session": session,
                "reply_message": bot_msg,
                "reply": reply_txt,
                "screening": None,
            }

    lang = session.language
    resolved_intent = _detect_intent(
        text,
        intent,
        in_intake=session.state in INTAKE_STEPS,
    )
    if text or cv_file or identity_payload:
        user_display = text or (
            f"Uploaded CV: {getattr(cv_file, 'name', 'resume')}"
            if cv_file
            else "Profile details submitted"
        )
        ChatbotMessage.objects.create(
            company=company,
            session=session,
            sender=ChatbotMessage.Sender.CANDIDATE,
            language=lang,
            intent=resolved_intent,
            text=user_display,
            external_message_id=external_message_id,
        )

    reply_text = ""
    reply_intent = resolved_intent
    screening_obj = None
    data = dict(session.collected_data_json or {})

    # 1. Explicit Recruiter Handoff
    if resolved_intent == "handoff":
        assignee = session.job.created_by if session.job_id else None
        if assignee is None:
            assignee = User.objects.filter(
                company=company,
                portal_type=PortalType.STAFF,
                is_active=True,
            ).first()
        session.handoff_requested = True
        session.handoff_reason = (text or "Candidate requested live recruiter assistance.")[:500]
        session.handoff_assigned_to = assignee
        session.state = ChatbotState.HANDOFF
        session.save()

        Notification.objects.create(
            company=company,
            recipient_user=assignee,
            portal_scope=PortalType.STAFF,
            title=f"Chatbot recruiter handoff ({lang.upper()})",
            message=(
                f"Session {str(session.id)[:8]} requested recruiter help: "
                f"{session.handoff_reason[:120]}"
            ),
        )
        record_audit_event(
            company=company,
            actor_user=actor_user,
            actor_email=(data.get("email_masked") or session.external_user_ref or "chatbot@candidate"),  # noqa: E501
            portal_scope="chatbot",
            action="chatbot.handoff_requested",
            module="chatbot",
            target_type="ChatbotSession",
            target_id=str(session.id),
            reason=session.handoff_reason,
        )
        reply_text = get_localized_text(lang, "handoff_done", company_name=company.name)

    # 2. Application Status Check (PR1-003: authenticated Candidate Portal session required)
    elif resolved_intent == "status_check":
        is_authenticated_candidate = (
            actor_user is not None
            and actor_user.portal_type == PortalType.CANDIDATE
            and actor_user.company_id == company.id
        )
        cand = None
        if is_authenticated_candidate:
            cand = session.candidate or Candidate.find_by_email(company, actor_user.email)
        elif session.identity_verified and session.candidate_id:
            cand = session.candidate

        if not (is_authenticated_candidate or session.identity_verified) or cand is None:
            if not (is_authenticated_candidate or session.identity_verified):
                reply_text = get_localized_text(lang, "status_need_verify")
            else:
                reply_text = get_localized_text(lang, "status_not_found", company_name=company.name)
        else:
            latest_app = (
                Application.objects.filter(company=company, candidate=cand)
                .select_related("job", "source")
                .order_by("-created_at")
                .first()
            )
            if latest_app is None:
                reply_text = get_localized_text(lang, "status_not_found", company_name=company.name)
            else:
                reply_text = get_localized_text(
                    lang,
                    "status_found",
                    job_title=latest_app.job.title,
                    status=latest_app.status,
                    source=latest_app.source.name if latest_app.source_id else "career_page",
                )

    # 3. Slot Booking Inquiry / Preference
    elif resolved_intent == "slot_booking":
        slot_txt = re.sub(r"^(book\s*slot|slot)\s*[:\-]?\s*", "", text or "", flags=re.IGNORECASE)
        slot_val = slot_txt.strip() or "Weekdays 11:00 AM IST"
        session.preferred_slot_note = slot_val[:200]
        data["preferred_slot"] = slot_val[:200]
        session.collected_data_json = data
        session.save(update_fields=["preferred_slot_note", "collected_data_json", "updated_at"])
        if session.candidate_id:
            session.candidate.availability = slot_val[:160]
            session.candidate.save(update_fields=["availability", "updated_at"])
        email_val = (
            decrypt_pii(data["email_encrypted"])
            if data.get("email_encrypted")
            else data.get("email", "")
        )
        wa_recipient = session.external_user_ref or data.get("phone")
        if session.channel == ChatbotChannel.WHATSAPP and wa_recipient:
            if has_inbound_whatsapp_conversation(company=company, recipient_phone=wa_recipient):
                dispatch_message(
                    company=company,
                    channel="whatsapp",
                    recipient=wa_recipient,
                    subject="Preferred Interview Slot Saved",
                    body=get_localized_text(lang, "slot_confirmed", slot=slot_val),
                    template_code="chatbot_slot_preference",
                )
        elif email_val:
            dispatch_message(
                company=company,
                channel="email",
                recipient=email_val,
                subject="Preferred Interview Slot Saved",
                body=get_localized_text(lang, "slot_confirmed", slot=slot_val),
                template_code="chatbot_slot_preference",
            )
        reply_text = get_localized_text(lang, "slot_confirmed", slot=slot_val)

    # 4. Shared AI Gateway FAQ answer
    elif resolved_intent == "faq":
        reply_text, _ = get_ai_gateway().answer_chatbot_question(
            company=company,
            question_text=text,
            language=lang,
            job=session.job,
            session_id=str(session.id),
        )

    # 5. Start or Advance 9-Field + CV Conversational Intake
    else:
        reply_intent = "intake"
        if session.state == ChatbotState.GREETING or resolved_intent == "start_intake":
            if (
                session.identity_verified
                and (data.get("email_encrypted") or data.get("email"))
                and data.get("consent_accepted")
            ):
                session.state = ChatbotState.COLLECT_EDUCATION
                reply_text = get_localized_text(lang, "ask_education")
            else:
                session.state = ChatbotState.COLLECT_IDENTITY
                reply_text = get_localized_text(lang, "ask_identity")
            session.save(update_fields=["state", "updated_at"])

        elif session.state == ChatbotState.COLLECT_IDENTITY:
            parsed_id = dict(identity_payload or {})
            if not parsed_id and text:
                parts = [p.strip() for p in re.split(r"[,;\n]+", text) if p.strip()]
                if len(parts) >= 3:
                    parsed_id = {
                        "full_name": parts[0],
                        "email": parts[1],
                        "phone": parts[2],
                        "consent_accepted": (
                            len(parts) >= 4
                            and parts[3].lower() in {"yes", "y", "true", "agree", "ஆம்", "हाँ"}
                        )
                        or "yes" in text.lower(),
                    }
            if not parsed_id.get("consent_accepted"):
                reply_text = get_localized_text(lang, "consent_required")
            else:
                try:
                    norm_phone = normalize_indian_phone(str(parsed_id.get("phone", "")))
                    email_val = str(parsed_id.get("email", "")).strip().lower()
                    if "@" not in email_val:
                        raise DjangoValidationError("Valid email is required.")
                    data.update(
                        {
                            "full_name": str(parsed_id.get("full_name", "")).strip() or "Candidate",
                            "email_encrypted": encrypt_pii(email_val),
                            "email_hmac": compute_email_hmac(str(company.id), email_val),
                            "email_masked": mask_email(email_val),
                            "phone": norm_phone,
                            "consent_accepted": True,
                        }
                    )
                    data.pop("email", None)
                    session.collected_data_json = data
                    session.state = ChatbotState.COLLECT_EDUCATION
                    session.save()
                    reply_text = get_localized_text(lang, "ask_education")
                except Exception:  # noqa: BLE001
                    reply_text = get_localized_text(lang, "ask_identity")

        elif session.state == ChatbotState.COLLECT_EDUCATION:
            data["education"] = (text or "").strip()[:200]
            session.collected_data_json = data
            session.state = ChatbotState.COLLECT_EXPERIENCE
            session.save()
            reply_text = get_localized_text(lang, "ask_experience")

        elif session.state == ChatbotState.COLLECT_EXPERIENCE:
            data["experience_years"] = _parse_experience_years(text)
            session.collected_data_json = data
            session.state = ChatbotState.COLLECT_ROLE
            session.save()
            reply_text = get_localized_text(lang, "ask_role")

        elif session.state == ChatbotState.COLLECT_ROLE:
            data["role"] = (text or "").strip()[:160]
            session.collected_data_json = data
            session.state = ChatbotState.COLLECT_SKILLS
            session.save()
            reply_text = get_localized_text(lang, "ask_skills")

        elif session.state == ChatbotState.COLLECT_SKILLS:
            skills_list = [s.strip() for s in re.split(r"[,;/•]+", text or "") if s.strip()]
            data["skills"] = skills_list[:25]
            session.collected_data_json = data
            session.state = ChatbotState.COLLECT_PROJECTS
            session.save()
            reply_text = get_localized_text(lang, "ask_projects")

        elif session.state == ChatbotState.COLLECT_PROJECTS:
            data["projects"] = (text or "").strip()[:500]
            session.collected_data_json = data
            session.state = ChatbotState.COLLECT_EXPECTED_SALARY
            session.save()
            reply_text = get_localized_text(lang, "ask_expected_salary")

        elif session.state == ChatbotState.COLLECT_EXPECTED_SALARY:
            data["expected_salary_inr"] = _parse_salary_inr(text)
            session.collected_data_json = data
            session.state = ChatbotState.COLLECT_NOTICE_PERIOD
            session.save()
            reply_text = get_localized_text(lang, "ask_notice_period")

        elif session.state == ChatbotState.COLLECT_NOTICE_PERIOD:
            data["notice_period_days"] = _parse_notice_days(text)
            session.collected_data_json = data
            session.state = ChatbotState.COLLECT_AVAILABILITY
            session.save()
            reply_text = get_localized_text(lang, "ask_availability")

        elif session.state == ChatbotState.COLLECT_AVAILABILITY:
            data["availability"] = (text or "").strip()[:160]
            session.collected_data_json = data
            session.state = ChatbotState.COLLECT_CV
            session.save()
            reply_text = get_localized_text(lang, "ask_cv")

        elif session.state == ChatbotState.COLLECT_CV:
            if cv_file is not None or (text or "").strip().lower() in {"skip", "done", "submit"}:
                data["cv_attached"] = cv_file is not None
                session.collected_data_json = data
                session.state = ChatbotState.COMPLETED
                session.save()
                candidate, application, screening_obj = _sync_candidate_and_application(
                    session, cv_file=cv_file, actor_user=actor_user
                )
                job_title = application.job.title if application else company.name
                if screening_obj is not None:
                    reply_text = get_localized_text(
                        lang,
                        "completed_screened",
                        full_name=candidate.full_name,
                        score=screening_obj.match_score,
                        outcome=screening_obj.final_outcome,
                        reason=screening_obj.reason_summary,
                    )
                else:
                    reply_text = get_localized_text(
                        lang,
                        "completed",
                        full_name=candidate.full_name,
                        job_title=job_title,
                        status=application.status if application else "profile_complete",
                    )
            else:
                reply_text = get_localized_text(lang, "ask_cv")
        else:
            # Session already completed -> pass question cleanly to Shared AI Gateway FAQ
            reply_text, _ = get_ai_gateway().answer_chatbot_question(
                company=company,
                question_text=text,
                language=lang,
                job=session.job,
                session_id=str(session.id),
            )

    bot_msg = ChatbotMessage.objects.create(
        company=company,
        session=session,
        sender=ChatbotMessage.Sender.BOT,
        language=lang,
        intent=reply_intent,
        text=reply_text,
    )
    return {
        "session": session,
        "reply_message": bot_msg,
        "reply": reply_text,
        "screening": screening_obj,
    }


_WA_PLACEHOLDER_MARKERS = ("dev-only", "change-me", "replace-with-", "placeholder")


def verify_whatsapp_signature(*, raw_body: bytes, signature_header: str) -> bool:
    """Verify Meta X-Hub-Signature-256 HMAC-SHA256 strictly in constant time (fail-closed)."""
    secret = (getattr(settings, "WHATSAPP_APP_SECRET", "") or "").strip()
    if (
        not secret
        or any(marker in secret.lower() for marker in _WA_PLACEHOLDER_MARKERS)
        or not signature_header
        or not signature_header.startswith("sha256=")
    ):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def _extract_whatsapp_message(payload: dict[str, Any]) -> tuple[str, str, str, str, dict | None]:
    """Extract (message_id, from_phone, text, language, optional_doc) from Meta or test JSON."""
    if "message_id" in payload and "from_phone" in payload:
        return (
            str(payload["message_id"]),
            str(payload["from_phone"]),
            str(payload.get("text", "")),
            str(payload.get("language", "")),
            payload.get("document"),
        )
    entries = payload.get("entry") or []
    for entry in entries:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            messages = value.get("messages") or []
            if messages:
                msg = messages[0]
                msg_id = str(msg.get("id", ""))
                from_phone = str(msg.get("from", ""))
                txt = (msg.get("text") or {}).get("body", "")
                if not txt and msg.get("interactive"):
                    inter = msg["interactive"]
                    txt = (inter.get("button_reply") or {}).get("title") or (
                        inter.get("list_reply") or {}
                    ).get("title", "")
                return msg_id, from_phone, txt, str(payload.get("language", "")), msg.get("document")  # noqa: E501
    return "", "", "", "", None


@dataclass
class WhatsAppWebhookOutcome:
    status_code: int
    payload: dict[str, Any]


@transaction.atomic
def process_whatsapp_webhook(
    *,
    company: Company,
    raw_body: bytes,
    signature_header: str,
    payload: dict[str, Any],
) -> WhatsAppWebhookOutcome:
    """Verify HMAC signature, enforce idempotent replay guard, and drive WhatsApp chatbot."""
    if not verify_whatsapp_signature(raw_body=raw_body, signature_header=signature_header):
        return WhatsAppWebhookOutcome(
            status_code=403,
            payload={"detail": "Invalid X-Hub-Signature-256 webhook signature."},
        )

    msg_id, from_phone, text, explicit_lang, doc_meta = _extract_whatsapp_message(payload)
    if not msg_id or not from_phone:
        return WhatsAppWebhookOutcome(
            status_code=400,
            payload={"detail": "Missing WhatsApp message id or sender phone."},
        )

    payload_hash = hashlib.sha256(raw_body).hexdigest()
    existing_evt = WhatsAppWebhookEvent.objects.filter(
        company=company,
        external_message_id=msg_id,
    ).first()
    if existing_evt is not None:
        cached = dict(existing_evt.response_payload_json or {})
        cached["duplicate_replayed"] = True
        return WhatsAppWebhookOutcome(status_code=200, payload=cached)

    normalized_phone = normalize_indian_phone(from_phone)
    session = (
        ChatbotSession.objects.filter(
            company=company,
            channel=ChatbotChannel.WHATSAPP,
            external_user_ref=normalized_phone,
        )
        .order_by("-created_at")
        .first()
    )
    if session is None:
        lang = explicit_lang if explicit_lang in ChatbotLanguage.values else ChatbotLanguage.ENGLISH
        session = create_chatbot_session(
            company=company,
            channel=ChatbotChannel.WHATSAPP,
            language=lang,
            external_user_ref=normalized_phone,
        )

    cv_file = None
    if isinstance(doc_meta, dict) and doc_meta.get("filename"):
        import base64

        b64 = doc_meta.get("content_base64")
        if b64:
            cv_file = SimpleUploadedFile(
                str(doc_meta["filename"]),
                base64.b64decode(b64),
                content_type=str(doc_meta.get("content_type", "application/pdf")),
            )

    turn = process_chatbot_turn(
        session=session,
        text=text,
        language=explicit_lang or None,
        cv_file=cv_file,
        identity_payload=payload.get("identity_payload"),
        external_message_id=msg_id,
    )
    updated_session = turn["session"]

    dispatch_message(
        company=company,
        channel="whatsapp",
        recipient=normalized_phone,
        subject="",
        body=turn["reply"],
        template_code=f"whatsapp_bot_{turn['reply_message'].intent}",
        idempotency_key=f"wa-reply:{company.id}:{msg_id}",
        metadata={
            "session_id": str(updated_session.id),
            "language": updated_session.language,
        },
    )

    resp_data = {
        "duplicate_replayed": False,
        "external_message_id": msg_id,
        "session_id": str(updated_session.id),
        "state": updated_session.state,
        "language": updated_session.language,
        "reply": turn["reply"],
        "candidate_id": (
            str(updated_session.candidate_id) if updated_session.candidate_id else None
        ),
        "application_id": (
            str(updated_session.application_id) if updated_session.application_id else None
        ),
    }
    WhatsAppWebhookEvent.objects.create(
        company=company,
        external_message_id=msg_id,
        from_phone=normalized_phone,
        payload_sha256=payload_hash,
        signature_valid=True,
        processing_status="processed",
        response_payload_json=resp_data,
    )
    return WhatsAppWebhookOutcome(status_code=200, payload=resp_data)
