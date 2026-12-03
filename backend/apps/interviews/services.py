"""M5 Scheduling, Calendar Sync, No-show/Reschedule & AI Round 1 Services."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import ConsentRecord, User
from apps.core.ai_gateway import get_ai_gateway
from apps.core.messaging import dispatch_message
from apps.core.whatsapp_policy import has_inbound_whatsapp_conversation
from apps.interviews.adapters import (
    sync_interview_to_calendar,
    synthesize_prompt_speech_metadata,
    transcribe_turn_with_azure_speech,
)
from apps.interviews.models import (
    CalendarProvider,
    Interview,
    InterviewerAvailability,
    InterviewMode,
    InterviewRecording,
    InterviewScorecard,
    InterviewStatus,
    InterviewTranscript,
)
from apps.interviews.storage import store_interview_recording_bytes
from apps.jobs.models import Application, ApplicationStatus
from apps.jobs.services import transition_application_status
from apps.tenants.models import Company, Notification
from apps.tenants.services import record_audit_event


def _validate_round1_bounds(round_type: str, question_count: int, duration_minutes: int) -> None:
    if round_type == "ai_round_1":
        if not (8 <= question_count <= 12):
            raise DjangoValidationError(
                "Round 1 AI interview must have between 8 and 12 questions."
            )
        if not (20 <= duration_minutes <= 30):
            raise DjangoValidationError(
                "Round 1 AI interview duration must be between 20 and 30 minutes."
            )


def _send_interview_notifications(
    *,
    interview: Interview,
    event_label: str,
    body_text: str,
) -> None:
    slot_key = (
        interview.scheduled_start_at.isoformat()
        if interview.scheduled_start_at
        else str(interview.created_at)
    )
    digest = hashlib.sha256(
        f"{event_label}:{slot_key}:{interview.reschedule_count}:{interview.no_show_count}".encode()
    ).hexdigest()[:12]
    dispatch_message(
        company=interview.company,
        channel="email",
        recipient=interview.candidate.email,
        subject=f"{event_label}: {interview.title}",
        body=body_text,
        template_code="interview_scheduled",
        idempotency_key=f"int-e:{interview.id}:{digest}",
        metadata={"interview_id": str(interview.id), "application_id": str(interview.application_id)},  # noqa: E501
    )
    try:
        phone = interview.candidate.get_phone_decrypted()
    except RuntimeError:
        phone = ""
    if phone and has_inbound_whatsapp_conversation(
        company=interview.company, recipient_phone=phone
    ):
        dispatch_message(
            company=interview.company,
            channel="whatsapp",
            recipient=phone,
            subject=event_label,
            body=body_text,
            template_code="interview_scheduled",
            idempotency_key=f"int-w:{interview.id}:{digest}",
            metadata={"interview_id": str(interview.id)},
        )
    if interview.candidate.portal_user_id:
        Notification.objects.create(
            company=interview.company,
            recipient_user=interview.candidate.portal_user,
            portal_scope="candidate",
            title=f"{event_label}: {interview.job.title}",
            message=body_text[:400],
            channel=Notification.Channel.IN_APP,
        )


@transaction.atomic
def create_interviewer_availability(
    *,
    company: Company,
    interviewer: User,
    start_at: datetime,
    end_at: datetime,
    job=None,
    timezone_name: str = "Asia/Kolkata",
    calendar_provider: str = CalendarProvider.MICROSOFT_OUTLOOK,
    actor_user: User | None = None,
    request=None,
) -> InterviewerAvailability:
    if interviewer.company_id != company.id:
        raise DjangoValidationError("Interviewer must belong to the same company.")
    if job is not None and job.company_id != company.id:
        raise DjangoValidationError("Job must belong to the same company.")
    if end_at <= start_at:
        raise DjangoValidationError("Slot end_at must be strictly after start_at.")

    slot = InterviewerAvailability(
        company=company,
        interviewer=interviewer,
        job=job,
        start_at=start_at,
        end_at=end_at,
        timezone=timezone_name or "Asia/Kolkata",
        calendar_provider=calendar_provider,
    )
    slot.full_clean()
    slot.save()
    record_audit_event(
        company=company,
        actor_user=actor_user or interviewer,
        action="interview.availability_created",
        module="interviews",
        target_type="InterviewerAvailability",
        target_id=str(slot.id),
        reason=f"Added slot {start_at.isoformat()} ({calendar_provider})",
        request=request,
    )
    return slot


def _bind_slot_locked(*, interview: Interview, slot_id: str) -> InterviewerAvailability:
    slot = InterviewerAvailability.objects.select_for_update().filter(
        id=slot_id,
        company_id=interview.company_id,
    ).first()
    if slot is None:
        raise DjangoValidationError("Selected availability slot does not exist in this company.")
    if slot.is_booked and interview.slot_id != slot.id:
        raise DjangoValidationError("Selected availability slot is already booked.")

    if interview.slot_id and interview.slot_id != slot.id:
        prev_slot = InterviewerAvailability.objects.select_for_update().filter(
            id=interview.slot_id
        ).first()
        if prev_slot is not None:
            prev_slot.is_booked = False
            prev_slot.save(update_fields=["is_booked", "updated_at"])

    slot.is_booked = True
    slot.save(update_fields=["is_booked", "updated_at"])

    interview.slot = slot
    interview.interviewer = slot.interviewer
    interview.scheduled_start_at = slot.start_at
    interview.scheduled_end_at = slot.start_at + timedelta(minutes=interview.duration_minutes)
    interview.calendar_provider = slot.calendar_provider
    sync = sync_interview_to_calendar(
        company_id=str(interview.company_id),
        interview_id=str(interview.id),
        provider=slot.calendar_provider,
        title=interview.title,
        start_at_iso=slot.start_at.isoformat(),
    )
    interview.external_calendar_event_id = sync.external_event_id
    interview.calendar_sync_mode = sync.effective_mode
    interview.meeting_link = sync.meeting_link
    return slot


@transaction.atomic
def schedule_round1_interview(
    *,
    company: Company,
    actor_user: User,
    application: Application,
    title: str = "",
    mode: str = InterviewMode.AI_VOICE_VIDEO,
    question_count: int = 8,
    duration_minutes: int = 25,
    calendar_provider: str = CalendarProvider.MICROSOFT_OUTLOOK,
    interviewer: User | None = None,
    slot_id: str | None = None,
    scheduled_start_at: datetime | None = None,
    request=None,
) -> Interview:
    """Create a Round 1 AI interview invite or auto-booked calendar session."""
    if application.company_id != company.id:
        raise DjangoValidationError("Application does not belong to this company.")
    if application.status in {
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.NOT_QUALIFIED,
    }:
        raise DjangoValidationError(
            f"Cannot schedule Round 1 for application in '{application.status}' status."
        )
    if interviewer is not None and interviewer.company_id != company.id:
        raise DjangoValidationError("Assigned interviewer must belong to this company.")

    _validate_round1_bounds("ai_round_1", question_count, duration_minutes)

    questions, _qgen_eval = get_ai_gateway().generate_round1_questions(
        company=company,
        job=application.job,
        candidate=application.candidate,
        application_id=str(application.id),
        question_count=question_count,
    )

    interview = Interview(
        company=company,
        application=application,
        job=application.job,
        candidate=application.candidate,
        scheduled_by=actor_user,
        interviewer=interviewer,
        round_number=1,
        round_type="ai_round_1",
        title=(title or f"Round 1 AI Interview — {application.job.title}").strip(),
        mode=mode,
        question_count=len(questions),
        duration_minutes=duration_minutes,
        calendar_provider=calendar_provider,
        questions_json=questions,
        status=InterviewStatus.PENDING_SLOT,
    )
    interview.full_clean()
    interview.save()

    if slot_id:
        _bind_slot_locked(interview=interview, slot_id=str(slot_id))
        interview.status = InterviewStatus.SCHEDULED
        interview.save()
        transition_application_status(
            application=application,
            to_status=ApplicationStatus.ROUND_1_SCHEDULED,
            actor=actor_user,
            reason=f"Round 1 scheduled for {interview.scheduled_start_at.isoformat()}",
            request=request,
        )
        _send_interview_notifications(
            interview=interview,
            event_label="Round 1 Interview Scheduled",
            body_text=(
                f"Your Round 1 interview for '{application.job.title}' is confirmed for "
                f"{interview.scheduled_start_at.isoformat()} ({interview.calendar_provider}). "
                f"Join link: {interview.meeting_link}"
            ),
        )
    elif scheduled_start_at is not None:
        interview.scheduled_start_at = scheduled_start_at
        interview.scheduled_end_at = scheduled_start_at + timedelta(minutes=duration_minutes)
        sync = sync_interview_to_calendar(
            company_id=str(company.id),
            interview_id=str(interview.id),
            provider=calendar_provider,
            title=interview.title,
            start_at_iso=scheduled_start_at.isoformat(),
        )
        interview.external_calendar_event_id = sync.external_event_id
        interview.calendar_sync_mode = sync.effective_mode
        interview.meeting_link = sync.meeting_link
        interview.status = InterviewStatus.SCHEDULED
        interview.save()
        transition_application_status(
            application=application,
            to_status=ApplicationStatus.ROUND_1_SCHEDULED,
            actor=actor_user,
            reason=f"Round 1 scheduled for {scheduled_start_at.isoformat()}",
            request=request,
        )
        _send_interview_notifications(
            interview=interview,
            event_label="Round 1 Interview Scheduled",
            body_text=(
                f"Your Round 1 interview for '{application.job.title}' is confirmed for "
                f"{scheduled_start_at.isoformat()}. Join link: {interview.meeting_link}"
            ),
        )
    else:
        _send_interview_notifications(
            interview=interview,
            event_label="Pick Your Round 1 Interview Slot",
            body_text=(
                f"Please sign in to the Candidate Portal and choose your preferred Round 1 "
                f"interview slot for '{application.job.title}'."
            ),
        )

    if interview.interviewer_id:
        Notification.objects.create(
            company=company,
            recipient_user=interview.interviewer,
            portal_scope="staff",
            title=f"Assigned Interview: {application.job.title}",
            message=f"You are assigned as reviewer/panelist for {application.candidate.full_name}.",
            channel=Notification.Channel.IN_APP,
        )

    record_audit_event(
        company=company,
        actor_user=actor_user,
        action="interview.created",
        module="interviews",
        target_type="Interview",
        target_id=str(interview.id),
        reason=f"Created Round 1 interview ({interview.status}) for {application.candidate.email}",
        metadata={"application_id": str(application.id), "slot_id": str(slot_id or "")},
        request=request,
    )
    return interview


@transaction.atomic
def book_candidate_slot(
    *,
    interview: Interview,
    slot_id: str,
    actor_user: User,
    request=None,
) -> Interview:
    if interview.status not in {InterviewStatus.PENDING_SLOT, InterviewStatus.NO_SHOW_RETRY}:
        raise DjangoValidationError(
            f"Slot booking is only allowed for pending/retry invites (current: {interview.status})."
        )
    _bind_slot_locked(interview=interview, slot_id=slot_id)
    interview.status = InterviewStatus.SCHEDULED
    interview.save()
    transition_application_status(
        application=interview.application,
        to_status=ApplicationStatus.ROUND_1_SCHEDULED,
        actor=actor_user,
        reason=f"Candidate booked Round 1 slot {interview.scheduled_start_at.isoformat()}",
        request=request,
    )
    _send_interview_notifications(
        interview=interview,
        event_label="Round 1 Interview Confirmed",
        body_text=(
            f"Your slot for '{interview.job.title}' is booked at "
            f"{interview.scheduled_start_at.isoformat()}. Join: {interview.meeting_link}"
        ),
    )
    record_audit_event(
        company=interview.company,
        actor_user=actor_user,
        action="interview.slot_booked",
        module="interviews",
        target_type="Interview",
        target_id=str(interview.id),
        reason=f"Candidate booked slot {slot_id}",
        request=request,
    )
    return interview


@transaction.atomic
def reschedule_candidate_interview(
    *,
    interview: Interview,
    new_slot_id: str,
    actor_user: User,
    reason: str = "",
    request=None,
) -> Interview:
    """Enforce Brief Section 6.3: candidate may reschedule strictly once."""
    if interview.status not in {InterviewStatus.SCHEDULED, InterviewStatus.RESCHEDULED}:
        raise DjangoValidationError("Only scheduled interviews can be rescheduled.")
    if interview.reschedule_count >= 1:
        raise DjangoValidationError(
            "Candidates can reschedule Round 1 only once. Contact recruiter for assistance."
        )

    _bind_slot_locked(interview=interview, slot_id=new_slot_id)
    interview.reschedule_count += 1
    interview.status = InterviewStatus.RESCHEDULED
    interview.save()

    _send_interview_notifications(
        interview=interview,
        event_label="Round 1 Interview Rescheduled",
        body_text=(
            f"Your interview for '{interview.job.title}' is rescheduled to "
            f"{interview.scheduled_start_at.isoformat()}. Calendar updated ({interview.calendar_provider})."  # noqa: E501
        ),
    )
    record_audit_event(
        company=interview.company,
        actor_user=actor_user,
        action="interview.rescheduled",
        module="interviews",
        target_type="Interview",
        target_id=str(interview.id),
        reason=reason.strip() or "Candidate used single reschedule allowance",
        metadata={"new_slot_id": str(new_slot_id), "reschedule_count": interview.reschedule_count},
        request=request,
    )
    return interview


@transaction.atomic
def record_interview_no_show(
    *,
    interview: Interview,
    actor_user: User | None,
    reason: str = "",
    request=None,
) -> Interview:
    """Apply Brief Section 6.3 No-show rule: 1st miss -> reminder + 1 retry slot; 2nd -> No-show."""
    if interview.status in {InterviewStatus.COMPLETED, InterviewStatus.CANCELLED, InterviewStatus.NO_SHOW}:  # noqa: E501
        raise DjangoValidationError(
            f"Cannot mark No-show from terminal status '{interview.status}'."
        )

    if interview.slot_id:
        slot = InterviewerAvailability.objects.select_for_update().filter(
            id=interview.slot_id
        ).first()
        if slot is not None:
            slot.is_booked = False
            slot.save(update_fields=["is_booked", "updated_at"])

    now = timezone.now()
    interview.no_show_count += 1
    interview.last_no_show_at = now
    interview.slot = None
    interview.scheduled_start_at = None
    interview.scheduled_end_at = None

    if interview.no_show_count == 1:
        interview.status = InterviewStatus.NO_SHOW_RETRY
        interview.save()
        _send_interview_notifications(
            interview=interview,
            event_label="Missed Interview Reminder — 1 Retry Slot Available",
            body_text=(
                f"We noticed you missed your Round 1 slot for '{interview.job.title}'. "
                "Please select one final retry slot in the Candidate Portal."
            ),
        )
        record_audit_event(
            company=interview.company,
            actor_user=actor_user,
            action="interview.no_show_retry_issued",
            module="interviews",
            target_type="Interview",
            target_id=str(interview.id),
            reason=reason.strip() or "First missed slot; reminder + 1 retry slot granted",
            request=request,
        )
    else:
        interview.status = InterviewStatus.NO_SHOW
        interview.save()
        transition_application_status(
            application=interview.application,
            to_status=ApplicationStatus.NO_SHOW,
            actor=actor_user,
            reason=reason.strip() or "Missed second scheduled/retry interview slot -> No-show",
            request=request,
        )
        _send_interview_notifications(
            interview=interview,
            event_label="Interview Closed as No-show",
            body_text=(
                f"Your application for '{interview.job.title}' was marked No-show after "
                "two missed interview slots."
            ),
        )
        record_audit_event(
            company=interview.company,
            actor_user=actor_user,
            action="interview.no_show_finalized",
            module="interviews",
            target_type="Interview",
            target_id=str(interview.id),
            reason=reason.strip() or "Repeated no-show marked No-show on application",
            request=request,
        )

    return interview


@transaction.atomic
def record_interview_consent(
    *,
    interview: Interview,
    actor_user: User,
    accepted: bool,
    request=None,
) -> Interview:
    """Persist DPDP 'I agree' recording consent or immediate mid-session withdrawal."""
    now = timezone.now()
    ConsentRecord.objects.create(
        company=interview.company,
        user=actor_user,
        consent_type="recording",
        policy_version="v1.0-dpdp-2023",
        accepted=accepted,
    )
    if accepted:
        interview.recording_consent_accepted = True
        interview.recording_consent_at = now
        interview.recording_withdrawn_at = None
        action_name = "interview.recording_consent_accepted"
    else:
        interview.recording_consent_accepted = False
        interview.recording_withdrawn_at = now
        action_name = "interview.recording_consent_withdrawn"

    interview.save(
        update_fields=[
            "recording_consent_accepted",
            "recording_consent_at",
            "recording_withdrawn_at",
            "updated_at",
        ]
    )
    record_audit_event(
        company=interview.company,
        actor_user=actor_user,
        action=action_name,
        module="interviews",
        target_type="Interview",
        target_id=str(interview.id),
        reason="Candidate explicit recording consent update",
        request=request,
    )
    return interview


@transaction.atomic
def start_ai_interview_room(
    *,
    interview: Interview,
    actor_user: User,
    request=None,
) -> dict[str, Any]:
    """Enter live AI interview room ONLY after explicit 'I agree' consent."""
    if interview.status not in {
        InterviewStatus.SCHEDULED,
        InterviewStatus.RESCHEDULED,
        InterviewStatus.IN_PROGRESS,
    }:
        raise DjangoValidationError(
            f"Interview must be scheduled before entering room (status: {interview.status})."
        )
    if interview.status != InterviewStatus.IN_PROGRESS and not interview.recording_consent_accepted:
        raise DjangoValidationError(
            'Explicit "I agree" recording consent is required before starting AI interview.'
        )

    if not interview.started_at:
        interview.started_at = timezone.now()
    interview.status = InterviewStatus.IN_PROGRESS
    interview.save(update_fields=["status", "started_at", "updated_at"])

    InterviewTranscript.objects.get_or_create(
        company=interview.company,
        interview=interview,
        defaults={
            "turns_json": [],
            "full_transcript_text": "",
            "speech_adapter_mode": "mock",
        },
    )
    record_audit_event(
        company=interview.company,
        actor_user=actor_user,
        action="interview.room_started",
        module="interviews",
        target_type="Interview",
        target_id=str(interview.id),
        reason="Candidate entered Round 1 AI room after explicit consent",
        request=request,
    )

    idx = min(interview.current_question_index, max(0, len(interview.questions_json) - 1))
    current_q = interview.questions_json[idx] if interview.questions_json else None
    tts_meta = (
        synthesize_prompt_speech_metadata(current_q["question_text"])
        if current_q
        else {"speech_adapter_mode": "mock"}
    )
    return {"interview": interview, "current_question": current_q, "speech": tts_meta}


@transaction.atomic
def submit_interview_turn(
    *,
    interview: Interview,
    actor_user: User,
    question_index: int,
    answer_text: str,
    duration_seconds: int = 0,
    used_voice: bool = False,
) -> dict[str, Any]:
    if interview.status != InterviewStatus.IN_PROGRESS:
        raise DjangoValidationError("Interview must be in progress to submit answers.")

    questions = list(interview.questions_json or [])
    if question_index < 0 or question_index >= len(questions):
        raise DjangoValidationError("Invalid question_index for this interview.")

    current_q = questions[question_index]
    cleaned_answer, speech_mode = transcribe_turn_with_azure_speech(spoken_transcript=answer_text)
    if not cleaned_answer:
        raise DjangoValidationError("Answer response cannot be empty.")

    transcript, _ = InterviewTranscript.objects.select_for_update().get_or_create(
        company=interview.company,
        interview=interview,
        defaults={
            "turns_json": [],
            "full_transcript_text": "",
            "speech_adapter_mode": speech_mode,
        },
    )
    turns = list(transcript.turns_json or [])
    # Update existing turn if candidate re-submits same question index, otherwise append cleanly
    turn_entry = {
        "question_index": question_index,
        "dimension": current_q.get("dimension", "technical"),
        "question_text": current_q.get("question_text", ""),
        "answer_text": cleaned_answer,
        "duration_seconds": duration_seconds,
        "used_voice": used_voice,
        "is_followup": bool(current_q.get("is_followup")),
        "timestamp": timezone.now().isoformat(),
    }
    turns = [t for t in turns if int(t.get("question_index", -1)) != question_index]
    turns.append(turn_entry)
    turns.sort(key=lambda t: int(t.get("question_index", 0)))
    transcript.turns_json = turns
    transcript.speech_adapter_mode = speech_mode
    transcript.full_transcript_text = "\n\n".join(
        f"Q{int(t['question_index']) + 1}: {t['question_text']}\nCandidate: {t['answer_text']}"
        for t in turns
    )
    transcript.save(
        update_fields=["turns_json", "full_transcript_text", "speech_adapter_mode", "updated_at"]
    )

    followup_generated = None
    if (
        not current_q.get("is_followup")
        and len(questions) < 12
        and question_index == interview.current_question_index
    ):
        followup_q, _ = get_ai_gateway().build_round1_followup_question(
            company=interview.company,
            job=interview.job,
            original_question=current_q,
            candidate_answer=cleaned_answer,
            interview_id=str(interview.id),
            next_index=question_index + 1,
        )
        if followup_q is not None:
            questions.insert(question_index + 1, followup_q)
            for new_i, q_item in enumerate(questions):
                q_item["index"] = new_i
            interview.questions_json = questions
            interview.question_count = len(questions)
            followup_generated = followup_q

    next_index = question_index + 1
    interview.current_question_index = min(next_index, len(questions))
    interview.save(
        update_fields=["questions_json", "question_count", "current_question_index", "updated_at"]
    )
    next_q = questions[next_index] if next_index < len(questions) else None
    tts_meta = synthesize_prompt_speech_metadata(next_q["question_text"]) if next_q else None

    return {
        "turn": turn_entry,
        "followup_generated": followup_generated,
        "next_question": next_q,
        "speech": tts_meta,
        "ready_to_complete": next_q is None,
        "total_questions": len(questions),
        "answered_count": len(turns),
    }


@transaction.atomic
def upload_interview_recording(
    *,
    interview: Interview,
    actor_user: User,
    uploaded_file,
    duration_seconds: int = 0,
    request=None,
) -> InterviewRecording:
    if not interview.recording_consent_accepted or interview.recording_withdrawn_at is not None:
        raise PermissionError(
            "Recording blocked: explicit candidate 'I agree' consent is required and active."
        )
    raw_bytes = uploaded_file.read()
    stored = store_interview_recording_bytes(
        company_id=str(interview.company_id),
        interview_id=str(interview.id),
        filename=uploaded_file.name,
        content_type=getattr(uploaded_file, "content_type", ""),
        raw_bytes=raw_bytes,
    )
    rec = InterviewRecording.objects.create(
        company=interview.company,
        interview=interview,
        file_path=stored.relative_path,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
        duration_seconds=max(0, int(duration_seconds)),
        storage_mode=stored.storage_mode,
        consent_verified=True,
    )
    record_audit_event(
        company=interview.company,
        actor_user=actor_user,
        action="interview.recording_uploaded",
        module="interviews",
        target_type="InterviewRecording",
        target_id=str(rec.id),
        reason="Stored consented Round 1 interview recording",
        metadata={"interview_id": str(interview.id), "size_bytes": rec.size_bytes},
        request=request,
    )
    return rec


@transaction.atomic
def complete_ai_interview(
    *,
    interview: Interview,
    actor_user: User | None = None,
    request=None,
) -> InterviewScorecard:
    if interview.status == InterviewStatus.COMPLETED and hasattr(interview, "scorecard"):
        return interview.scorecard
    if interview.status != InterviewStatus.IN_PROGRESS:
        raise DjangoValidationError("Only an in-progress interview can be finalized.")

    transcript = getattr(interview, "transcript", None)
    turns = list(transcript.turns_json) if transcript else []
    if not turns:
        raise DjangoValidationError("At least one answered question is required to score Round 1.")

    output = get_ai_gateway().evaluate_round1_interview(
        company=interview.company,
        interview_id=str(interview.id),
        job=interview.job,
        questions=list(interview.questions_json or []),
        turns=turns,
    )
    scorecard, _ = InterviewScorecard.objects.update_or_create(
        company=interview.company,
        interview=interview,
        defaults={
            "technical_score": output.technical_score,
            "problem_solving_score": output.problem_solving_score,
            "practical_score": output.practical_score,
            "communication_score": output.communication_score,
            "confidence_score": output.confidence_score,
            "weighted_total_score": output.weighted_total_score,
            "passed": output.passed,
            "strengths_json": output.strengths,
            "weak_areas_json": output.weak_areas,
            "evidence_json": output.evidence_items,
            "summary_reason": output.reason_summary,
            "model_version": output.model_version,
            "ai_evaluation": output.ai_evaluation,
        },
    )

    interview.status = InterviewStatus.COMPLETED
    interview.completed_at = timezone.now()
    interview.passed = output.passed
    interview.save(update_fields=["status", "completed_at", "passed", "updated_at"])

    if output.passed:
        transition_application_status(
            application=interview.application,
            to_status=ApplicationStatus.ROUND_1_PASSED,
            actor=actor_user,
            reason=f"Round 1 AI interview passed ({output.weighted_total_score}% >= 60%)",
            request=request,
        )

    record_audit_event(
        company=interview.company,
        actor_user=actor_user,
        action="interview.completed_scored",
        module="interviews",
        target_type="Interview",
        target_id=str(interview.id),
        reason=output.reason_summary,
        metadata={"weighted_total_score": output.weighted_total_score, "passed": output.passed},
        request=request,
    )
    return scorecard


@transaction.atomic
def save_human_interview_notes(
    *,
    interview: Interview,
    reviewer: User,
    notes: str,
    request=None,
) -> InterviewScorecard:
    cleaned = (notes or "").strip()
    if not cleaned:
        raise DjangoValidationError("Review feedback notes cannot be empty.")
    scorecard = getattr(interview, "scorecard", None)
    if scorecard is None:
        raise DjangoValidationError("Scorecard does not exist until interview is completed.")
    scorecard.human_reviewer = reviewer
    scorecard.human_notes = cleaned
    scorecard.human_reviewed_at = timezone.now()
    scorecard.save(
        update_fields=["human_reviewer", "human_notes", "human_reviewed_at", "updated_at"]
    )
    record_audit_event(
        company=interview.company,
        actor_user=reviewer,
        action="interview.human_feedback_saved",
        module="interviews",
        target_type="InterviewScorecard",
        target_id=str(scorecard.id),
        reason=cleaned[:300],
        metadata={"interview_id": str(interview.id)},
        request=request,
    )
    return scorecard
