"""Secure CV & attachment storage adapter (private tenant paths, magic-byte validation)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from django.core.exceptions import ValidationError

from apps.core import file_service
from apps.tenants.services import get_tenant_storage_root as get_tenant_storage_root

__all__ = [
    "ALLOWED_CV_EXTENSIONS",
    "MAX_CV_SIZE_BYTES",
    "OLE2_MAGIC",
    "StoredCVResult",
    "delete_tenant_private_bytes",
    "get_tenant_storage_root",
    "issue_cv_download_token",
    "issue_scoped_download_token",
    "read_cv_bytes",
    "read_tenant_private_bytes",
    "store_cv_bytes",
    "store_tenant_private_bytes",
    "validate_cv_upload",
    "verify_cv_download_token",
    "verify_scoped_download_token",
]

MAX_CV_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_CV_EXTENSIONS: dict[str, tuple[str, ...]] = {
    ".pdf": ("application/pdf",),
    ".docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
    ),
    ".doc": ("application/msword", "application/octet-stream"),
}

OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


@dataclass(frozen=True)
class StoredCVResult:
    relative_path: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    storage_mode: str


def _detect_magic_format(raw_bytes: bytes) -> str | None:
    import io
    import zipfile

    if raw_bytes.startswith(b"%PDF-"):
        return ".pdf"
    if raw_bytes.startswith(OLE2_MAGIC):
        return ".doc"
    if raw_bytes.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                names = set(zf.namelist())
                if "[Content_Types].xml" in names or any(n.startswith("word/") for n in names):
                    return ".docx"
        except zipfile.BadZipFile:
            return None
    return None


def validate_cv_upload(filename: str, content_type: str, raw_bytes: bytes) -> str:
    """Validate extension, size limit, and binary magic bytes (prevents spoofed uploads)."""
    if not raw_bytes:
        raise ValidationError("Uploaded CV file is empty.")
    if len(raw_bytes) > MAX_CV_SIZE_BYTES:
        raise ValidationError("CV file exceeds the 10 MB maximum size limit.")

    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_CV_EXTENSIONS:
        raise ValidationError("Unsupported CV format. Only PDF, DOCX, and DOC files are allowed.")

    detected = _detect_magic_format(raw_bytes)
    if detected != ext:
        raise ValidationError(
            "File content signature does not match declared CV extension (.pdf / .docx / .doc)."
        )

    normalized_ct = (content_type or "").split(";")[0].strip().lower()
    if normalized_ct and normalized_ct not in ALLOWED_CV_EXTENSIONS[ext]:
        raise ValidationError("Unexpected MIME content-type for uploaded CV file.")

    return ext


def store_cv_bytes(
    *,
    company_id: str,
    application_id: str,
    filename: str,
    content_type: str,
    raw_bytes: bytes,
) -> StoredCVResult:
    """Validate and persist a CV under company_id/cvs/ using the shared file_service."""
    ext = validate_cv_upload(filename, content_type, raw_bytes)
    resolved_ct = ALLOWED_CV_EXTENSIONS[ext][0]
    stored = file_service.upload(
        company_id=company_id,
        subdir="cvs",
        record_id=application_id,
        filename=filename or f"resume{ext}",
        raw_bytes=raw_bytes,
        content_type=resolved_ct,
    )
    return StoredCVResult(
        relative_path=stored.relative_path,
        original_filename=stored.original_filename,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        storage_mode=stored.storage_mode,
    )


def read_cv_bytes(*, company_id: str, relative_path: str) -> bytes:
    """Safely read private CV bytes verifying strict company_id path ownership."""
    return file_service.read(company_id=company_id, relative_path=relative_path)


def issue_cv_download_token(*, company_id: str, application_id: str, user_id: str) -> str:
    """Create a short-lived signed download token bound to company, application, and actor."""
    return file_service.get_url(
        company_id=company_id,
        relative_path=f"{company_id}/cvs/{application_id}",
        record_id=application_id,
        user_id=user_id,
        salt="crm-private-cv-download",
    )


def verify_cv_download_token(
    token: str,
    *,
    company_id: str,
    application_id: str,
    user_id: str,
    max_age_seconds: int = 300,
) -> bool:
    return file_service.verify_download_token(
        token,
        company_id=company_id,
        record_id=application_id,
        user_id=user_id,
        salt="crm-private-cv-download",
        max_age_seconds=max_age_seconds,
    )


def store_tenant_private_bytes(
    *,
    company_id: str,
    subdir: str,
    record_id: str,
    ext: str,
    raw_bytes: bytes,
) -> tuple[str, str]:
    """Store binary bytes under company_id/<subdir>/<record_id>/ via shared file_service."""
    stored = file_service.upload(
        company_id=company_id,
        subdir=subdir,
        record_id=record_id,
        filename=f"asset{ext}",
        raw_bytes=raw_bytes,
    )
    return stored.relative_path, stored.storage_mode


def read_tenant_private_bytes(*, company_id: str, subdir: str, relative_path: str) -> bytes:
    """Read private tenant bytes verifying strict company_id and subdir ownership."""
    return file_service.read(
        company_id=company_id,
        subdir=subdir,
        relative_path=relative_path,
    )


def issue_scoped_download_token(
    *,
    salt: str,
    company_id: str,
    record_id: str,
    user_id: str,
) -> str:
    return file_service.get_url(
        company_id=company_id,
        relative_path=f"{company_id}/{record_id}",
        record_id=record_id,
        user_id=user_id,
        salt=salt,
    )


def verify_scoped_download_token(
    token: str,
    *,
    salt: str,
    company_id: str,
    record_id: str,
    user_id: str,
    max_age_seconds: int = 300,
) -> bool:
    return file_service.verify_download_token(
        token,
        company_id=company_id,
        record_id=record_id,
        user_id=user_id,
        salt=salt,
        max_age_seconds=max_age_seconds,
    )


def delete_tenant_private_bytes(*, company_id: str, relative_path: str) -> bool:
    """Safely remove a stored private asset via shared file_service verifying company_id."""
    return file_service.delete(company_id=company_id, relative_path=relative_path)
