"""Private tenant-scoped proctoring evidence & ID photo storage adapter."""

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

MAX_EVIDENCE_SIZE_BYTES = 15 * 1024 * 1024  # 15 MB for 10-second clips or ID screenshots

ALLOWED_EVIDENCE_EXTENSIONS: dict[str, tuple[str, ...]] = {
    ".png": ("image/png",),
    ".jpg": ("image/jpeg",),
    ".jpeg": ("image/jpeg",),
    ".webm": ("video/webm", "application/octet-stream"),
    ".mp4": ("video/mp4", "application/octet-stream"),
}


@dataclass(frozen=True)
class StoredProctoringAsset:
    relative_path: str
    content_type: str
    size_bytes: int
    storage_mode: str


def _detect_media_magic(raw_bytes: bytes) -> str | None:
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if raw_bytes.startswith(b"\x1a\x45\xdf\xa3"):
        return ".webm"
    if len(raw_bytes) >= 12 and raw_bytes[4:8] == b"ftyp":
        return ".mp4"
    return None


def validate_proctoring_asset(filename: str, content_type: str, raw_bytes: bytes) -> str:
    """Validate screenshot/10s-clip extension, byte size, and binary magic header."""
    if not raw_bytes:
        raise ValidationError("Uploaded proctoring evidence is empty.")
    if len(raw_bytes) > MAX_EVIDENCE_SIZE_BYTES:
        raise ValidationError("Proctoring evidence exceeds the 15 MB maximum limit.")

    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EVIDENCE_EXTENSIONS:
        raise ValidationError("Unsupported evidence format. Allowed: PNG, JPG, WEBM, MP4.")

    detected = _detect_media_magic(raw_bytes)
    canonical_ext = ".jpg" if ext == ".jpeg" else ext
    if detected != canonical_ext:
        raise ValidationError("Proctoring binary signature does not match file extension.")

    normalized_ct = (content_type or "").split(";")[0].strip().lower()
    if normalized_ct and normalized_ct not in ALLOWED_EVIDENCE_EXTENSIONS[ext]:
        raise ValidationError("Unexpected MIME content-type for proctoring evidence.")
    return ext


def store_proctoring_bytes(
    *,
    company_id: str,
    attempt_id: str,
    filename: str,
    content_type: str,
    raw_bytes: bytes,
) -> StoredProctoringAsset:
    """Store ID photos or 10s violation clips strictly under company_id/proctoring/."""
    ext = validate_proctoring_asset(filename, content_type, raw_bytes)
    rel_path, storage_mode = store_tenant_private_bytes(
        company_id=company_id,
        subdir="proctoring",
        record_id=attempt_id,
        ext=ext,
        raw_bytes=raw_bytes,
    )
    resolved_ct = ALLOWED_EVIDENCE_EXTENSIONS[ext][0]
    return StoredProctoringAsset(
        relative_path=rel_path,
        content_type=resolved_ct,
        size_bytes=len(raw_bytes),
        storage_mode=storage_mode,
    )


def read_proctoring_bytes(*, company_id: str, relative_path: str) -> bytes:
    """Read private proctoring clip/screenshot bytes verifying strict tenant & subdir prefix."""
    return read_tenant_private_bytes(
        company_id=company_id,
        subdir="proctoring",
        relative_path=relative_path,
    )


def issue_proctoring_download_token(
    *,
    company_id: str,
    violation_id: str,
    user_id: str,
) -> str:
    return issue_scoped_download_token(
        salt="crm-private-proctoring-evidence",
        company_id=company_id,
        record_id=violation_id,
        user_id=user_id,
    )


def verify_proctoring_download_token(
    token: str,
    *,
    company_id: str,
    violation_id: str,
    user_id: str,
    max_age_seconds: int = 300,
) -> bool:
    return verify_scoped_download_token(
        token,
        salt="crm-private-proctoring-evidence",
        company_id=company_id,
        record_id=violation_id,
        user_id=user_id,
        max_age_seconds=max_age_seconds,
    )
