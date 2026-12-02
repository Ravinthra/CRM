"""Outlook/Google Calendar & Azure Speech adapters for M5 Scheduling & AI Interview."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from apps.core.adapters import (
    AzureSpeechAdapter,
    GoogleCalendarAdapter,
    IntegrationMode,
    MicrosoftGraphAdapter,
)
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
    """Return Azure Speech TTS synthesis descriptor (honest mock mode without Azure Speech key)."""
    speech_status = AzureSpeechAdapter().get_status()
    return {
        "speech_adapter_mode": speech_status.effective_mode,
        "voice_name": "en-IN-NeerjaNeural" if language == "en" else "en-IN-PrabhatNeural",
        "ssml_preview": f"<speak>{question_text}</speak>",
    }


def transcribe_turn_with_azure_speech(
    *,
    spoken_transcript: str,
    audio_filename: str = "",
) -> tuple[str, str]:
    """Normalize speech-to-text transcript through Azure Speech adapter boundary."""
    speech_status = AzureSpeechAdapter().get_status()
    cleaned = (spoken_transcript or "").strip()
    if not cleaned and audio_filename:
        cleaned = f"[Audio captured ({speech_status.effective_mode} STT): {audio_filename}]"
    return cleaned, speech_status.effective_mode
