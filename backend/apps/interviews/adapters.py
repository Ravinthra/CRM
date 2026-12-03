"""Outlook/Google Calendar & Shared Speech Provider adapters for M5 Scheduling & AI Interview."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from apps.core.adapters import (
    GoogleCalendarAdapter,
    IntegrationMode,
    MicrosoftGraphAdapter,
)
from apps.core.ai_gateway import get_ai_gateway
from apps.interviews.models import CalendarProvider


@dataclass(frozen=True)
class CalendarSyncResult:
    provider: str
    effective_mode: str
    external_event_id: str
    meeting_link: str


def sync_interview_to_calendar(
    *,
    company_id: str,
    interview_id: str,
    provider: str,
    title: str,
    start_at_iso: str,
) -> CalendarSyncResult:
    """Sync scheduled interview to Outlook/Google adapter or return honest mock sync."""
    if provider == CalendarProvider.MICROSOFT_OUTLOOK:
        status = MicrosoftGraphAdapter().get_status()
        event_id = f"ms-cal-{uuid4().hex[:12]}"
        meeting_link = f"https://teams.microsoft.com/l/meetup-join/mock-{interview_id[:8]}"
    elif provider == CalendarProvider.GOOGLE_CALENDAR:
        status = GoogleCalendarAdapter().get_status()
        event_id = f"gcal-{uuid4().hex[:12]}"
        meeting_link = f"https://meet.google.com/mock-{interview_id[:8]}"
    else:
        return CalendarSyncResult(
            provider=CalendarProvider.INTERNAL,
            effective_mode=IntegrationMode.MOCK.value,
            external_event_id=f"crm-cal-{uuid4().hex[:12]}",
            meeting_link=f"/candidate/interviews/{interview_id}",
        )

    if status.effective_mode == IntegrationMode.LIVE.value:
        raise RuntimeError(
            f"{provider} live calendar sync requires provisioned OAuth credentials."
        )

    return CalendarSyncResult(
        provider=provider,
        effective_mode=status.effective_mode,
        external_event_id=event_id,
        meeting_link=meeting_link,
    )


def synthesize_prompt_speech_metadata(question_text: str, language: str = "en") -> dict:
    """Return TTS synthesis descriptor through shared AI / Speech service boundary."""
    return get_ai_gateway().synthesize_speech_metadata(
        question_text=question_text,
        language=language,
    )


def transcribe_turn_with_azure_speech(
    *,
    spoken_transcript: str,
    audio_filename: str = "",
) -> tuple[str, str]:
    """Normalize speech-to-text transcript through shared speech provider (Gemini Audio / Azure Speech)."""  # noqa: E501
    return get_ai_gateway().speech_to_text(
        spoken_transcript=spoken_transcript,
        audio_filename=audio_filename,
    )
