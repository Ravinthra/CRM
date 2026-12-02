"""Secure CV & attachment storage adapter (private tenant paths, magic-byte validation)."""

from __future__ import annotations

import hashlib
import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner

from apps.core.adapters import AzureBlobAdapter, IntegrationMode
from apps.tenants.services import get_tenant_storage_root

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
    """Validate and persist a CV under company_id/cvs/ using the Blob Storage adapter."""
    ext = validate_cv_upload(filename, content_type, raw_bytes)
    digest = hashlib.sha256(raw_bytes).hexdigest()
    safe_original = Path(filename or f"resume{ext}").name[:255]
    adapter_status = AzureBlobAdapter().get_status()
    storage_mode = adapter_status.effective_mode

    if storage_mode == IntegrationMode.LIVE.value:
        # Azure Blob SDK upload path is deferred until Azure credentials are provisioned.
        raise RuntimeError("Azure Blob live storage requires provisioned credentials.")

    tenant_root = get_tenant_storage_root(company_id)
    target_dir = tenant_root / "cvs" / str(application_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    blob_name = f"{uuid4()}{ext}"
    target_file = (target_dir / blob_name).resolve()
    if tenant_root not in target_file.parents:
        raise ValidationError("Invalid tenant CV storage path.")
    target_file.write_bytes(raw_bytes)

    rel_path = f"{company_id}/cvs/{application_id}/{blob_name}"
    resolved_ct = ALLOWED_CV_EXTENSIONS[ext][0]
    return StoredCVResult(
        relative_path=rel_path,
        original_filename=safe_original,
        content_type=resolved_ct,
        size_bytes=len(raw_bytes),
        sha256=digest,
        storage_mode=storage_mode,
    )


def read_cv_bytes(*, company_id: str, relative_path: str) -> bytes:
    """Safely read private CV bytes verifying strict company_id path ownership."""
    expected_prefix = f"{company_id}/"
    if not relative_path or not relative_path.startswith(expected_prefix):
        raise PermissionError("Cross-tenant CV read blocked.")
    tenant_root = get_tenant_storage_root(company_id)
    inner = relative_path[len(expected_prefix) :]
    target = (tenant_root / inner).resolve()
    if tenant_root not in target.parents or not target.exists():
        raise FileNotFoundError("Stored CV file not found.")
    return target.read_bytes()


def issue_cv_download_token(*, company_id: str, application_id: str, user_id: str) -> str:
    """Create a short-lived signed download token bound to company, application, and actor."""
    signer = TimestampSigner(salt="crm-private-cv-download")
    return signer.sign(f"{company_id}:{application_id}:{user_id}")


def verify_cv_download_token(
    token: str,
    *,
    company_id: str,
    application_id: str,
    user_id: str,
    max_age_seconds: int = 300,
) -> bool:
    signer = TimestampSigner(salt="crm-private-cv-download")
    try:
        value = signer.unsign(token, max_age=max_age_seconds)
    except (BadSignature, SignatureExpired):
        return False
    return value == f"{company_id}:{application_id}:{user_id}"


def store_tenant_private_bytes(
    *,
    company_id: str,
    subdir: str,
    record_id: str,
    ext: str,
    raw_bytes: bytes,
) -> tuple[str, str]:
    """Store binary bytes under company_id/<subdir>/<record_id>/ enforcing path safety."""
    adapter_status = AzureBlobAdapter().get_status()
    storage_mode = adapter_status.effective_mode
    if storage_mode == IntegrationMode.LIVE.value:
        raise RuntimeError("Azure Blob live storage requires provisioned credentials.")

    tenant_root = get_tenant_storage_root(company_id)
    target_dir = tenant_root / subdir / str(record_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    blob_name = f"{uuid4()}{ext}"
    target_file = (target_dir / blob_name).resolve()
    if tenant_root not in target_file.parents:
        raise ValidationError(f"Invalid tenant storage path for {subdir}.")
    target_file.write_bytes(raw_bytes)
    return f"{company_id}/{subdir}/{record_id}/{blob_name}", storage_mode


def read_tenant_private_bytes(*, company_id: str, subdir: str, relative_path: str) -> bytes:
    """Read private tenant bytes verifying strict company_id and subdir ownership."""
    expected_prefix = f"{company_id}/{subdir}/"
    if not relative_path or not relative_path.startswith(expected_prefix):
        raise PermissionError(f"Cross-tenant {subdir} read blocked.")
    tenant_root = get_tenant_storage_root(company_id)
    inner = relative_path[len(f"{company_id}/") :]
    target = (tenant_root / inner).resolve()
    if tenant_root not in target.parents or not target.exists():
        raise FileNotFoundError(f"Stored {subdir} file not found.")
    return target.read_bytes()


def issue_scoped_download_token(
    *,
    salt: str,
    company_id: str,
    record_id: str,
    user_id: str,
) -> str:
    signer = TimestampSigner(salt=salt)
    return signer.sign(f"{company_id}:{record_id}:{user_id}")


def verify_scoped_download_token(
    token: str,
    *,
    salt: str,
    company_id: str,
    record_id: str,
    user_id: str,
    max_age_seconds: int = 300,
) -> bool:
    signer = TimestampSigner(salt=salt)
    try:
        value = signer.unsign(token, max_age=max_age_seconds)
    except (BadSignature, SignatureExpired):
        return False
    return value == f"{company_id}:{record_id}:{user_id}"


def delete_tenant_private_bytes(*, company_id: str, relative_path: str) -> bool:
    """Safely remove a stored private asset inside local_storage verifying company_id prefix."""
    if not relative_path:
        return False
    expected_prefix = f"{company_id}/"
    if not relative_path.startswith(expected_prefix):
        raise PermissionError("Cross-tenant storage deletion blocked.")
    tenant_root = get_tenant_storage_root(company_id)
    inner = relative_path[len(expected_prefix) :]
    target = (tenant_root / inner).resolve()
    if tenant_root not in target.parents:
        raise ValidationError("Invalid tenant storage deletion path.")
    if target.exists() and target.is_file():
        target.unlink()
        return True
    return False
