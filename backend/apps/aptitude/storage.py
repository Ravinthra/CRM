"""Private tenant-scoped proctoring evidence & ID photo storage adapter."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner

from apps.core.adapters import AzureBlobAdapter, IntegrationMode
from apps.tenants.services import get_tenant_storage_root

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
    adapter_status = AzureBlobAdapter().get_status()
    storage_mode = adapter_status.effective_mode
    if storage_mode == IntegrationMode.LIVE.value:
        raise RuntimeError("Azure Blob live storage requires provisioned credentials.")

    tenant_root = get_tenant_storage_root(company_id)
    target_dir = tenant_root / "proctoring" / str(attempt_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    blob_name = f"{uuid4()}{ext}"
    target_file = (target_dir / blob_name).resolve()
    if tenant_root not in target_file.parents:
        raise ValidationError("Invalid tenant proctoring storage path.")
    target_file.write_bytes(raw_bytes)

    rel_path = f"{company_id}/proctoring/{attempt_id}/{blob_name}"
    resolved_ct = ALLOWED_EVIDENCE_EXTENSIONS[ext][0]
    return StoredProctoringAsset(
        relative_path=rel_path,
        content_type=resolved_ct,
        size_bytes=len(raw_bytes),
        storage_mode=storage_mode,
    )


def read_proctoring_bytes(*, company_id: str, relative_path: str) -> bytes:
    """Safely read private proctoring clip/screenshot enforcing company_id boundary."""
    expected_prefix = f"{company_id}/proctoring/"
    if not relative_path or not relative_path.startswith(expected_prefix):
        raise PermissionError("Cross-tenant proctoring evidence read blocked.")
    tenant_root = get_tenant_storage_root(company_id)
    inner = relative_path[len(f"{company_id}/") :]
    target = (tenant_root / inner).resolve()
    if tenant_root not in target.parents or not target.exists():
        raise FileNotFoundError("Stored proctoring evidence not found.")
    return target.read_bytes()


def issue_proctoring_download_token(
    *,
    company_id: str,
    violation_id: str,
    user_id: str,
) -> str:
    signer = TimestampSigner(salt="crm-private-proctoring-evidence")
    return signer.sign(f"{company_id}:{violation_id}:{user_id}")


def verify_proctoring_download_token(
    token: str,
    *,
    company_id: str,
    violation_id: str,
    user_id: str,
    max_age_seconds: int = 300,
) -> bool:
    signer = TimestampSigner(salt="crm-private-proctoring-evidence")
    try:
        value = signer.unsign(token, max_age=max_age_seconds)
    except (BadSignature, SignatureExpired):
        return False
    return value == f"{company_id}:{violation_id}:{user_id}"
