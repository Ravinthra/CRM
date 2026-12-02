"""Private tenant-scoped interview recording upload & short-lived download helper."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from django.core.exceptions import ValidationError

from apps.core.storage import (
    issue_scoped_download_token,
    read_tenant_private_bytes,
    store_tenant_private_bytes,
    verify_scoped_download_token,
)

MAX_RECORDING_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB per consented audio/video segment
RECORDING_SALT = "crm-private-interview-recording"

ALLOWED_RECORDING_EXTENSIONS: dict[str, tuple[str, ...]] = {
    ".webm": ("video/webm", "audio/webm", "application/octet-stream"),
    ".mp4": ("video/mp4", "audio/mp4", "application/octet-stream"),
    ".wav": ("audio/wav", "audio/x-wav", "application/octet-stream"),
}


@dataclass(frozen=True)
class StoredRecordingAsset:
    relative_path: str
    content_type: str
    size_bytes: int
    storage_mode: str


def _detect_recording_magic(raw_bytes: bytes) -> str | None:
    if raw_bytes.startswith(b"\x1a\x45\xdf\xa3"):
        return ".webm"
    if len(raw_bytes) >= 12 and raw_bytes[4:8] == b"ftyp":
        return ".mp4"
    if len(raw_bytes) >= 12 and raw_bytes.startswith(b"RIFF") and raw_bytes[8:12] == b"WAVE":
        return ".wav"
    return None


def validate_recording_upload(filename: str, content_type: str, raw_bytes: bytes) -> str:
    if not raw_bytes:
        raise ValidationError("Uploaded interview recording is empty.")
    if len(raw_bytes) > MAX_RECORDING_SIZE_BYTES:
        raise ValidationError("Recording file exceeds 50 MB limit.")
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_RECORDING_EXTENSIONS:
        raise ValidationError("Unsupported recording format. Allowed: WEBM, MP4, WAV.")
    if _detect_recording_magic(raw_bytes) != ext:
        raise ValidationError("Recording file signature does not match declared extension.")
    normalized_ct = (content_type or "").split(";")[0].strip().lower()
    if normalized_ct and normalized_ct not in ALLOWED_RECORDING_EXTENSIONS[ext]:
        raise ValidationError("Unexpected MIME content-type for interview recording.")
    return ext


def store_interview_recording_bytes(
    *,
    company_id: str,
    interview_id: str,
    filename: str,
    content_type: str,
    raw_bytes: bytes,
) -> StoredRecordingAsset:
    ext = validate_recording_upload(filename, content_type, raw_bytes)
    rel_path, storage_mode = store_tenant_private_bytes(
        company_id=company_id,
        subdir="recordings",
        record_id=interview_id,
        ext=ext,
        raw_bytes=raw_bytes,
    )
    normalized_ct = (content_type or "").split(";")[0].strip().lower()
    resolved_ct = (
        normalized_ct
        if normalized_ct in ALLOWED_RECORDING_EXTENSIONS[ext]
        else ALLOWED_RECORDING_EXTENSIONS[ext][0]
    )
    return StoredRecordingAsset(
        relative_path=rel_path,
        content_type=resolved_ct,
        size_bytes=len(raw_bytes),
        storage_mode=storage_mode,
    )


def read_interview_recording_bytes(*, company_id: str, relative_path: str) -> bytes:
    return read_tenant_private_bytes(
        company_id=company_id,
        subdir="recordings",
        relative_path=relative_path,
    )


def issue_recording_download_token(*, company_id: str, recording_id: str, user_id: str) -> str:
    return issue_scoped_download_token(
        salt=RECORDING_SALT,
        company_id=company_id,
        record_id=recording_id,
        user_id=user_id,
    )


def verify_recording_download_token(
    token: str,
    *,
    company_id: str,
    recording_id: str,
    user_id: str,
    max_age_seconds: int = 300,
) -> bool:
    return verify_scoped_download_token(
        token,
        salt=RECORDING_SALT,
        company_id=company_id,
        record_id=recording_id,
        user_id=user_id,
        max_age_seconds=max_age_seconds,
    )
