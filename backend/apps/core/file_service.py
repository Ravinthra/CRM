"""Single Shared File Service (Cloudinary in dev, Azure Blob Storage in prod).

All binary asset persistence (CVs, proctoring clips, interview recordings,
offer PDFs, onboarding docs) routes through `upload`, `get_url`, `read`, `delete`.
Feature modules must never call Cloudinary or Azure Blob SDKs directly.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner

from apps.core.adapters import (
    AzureBlobAdapter,
    CloudinaryAdapter,
    IntegrationMode,
    get_active_file_storage_provider,
)
from apps.tenants.services import get_tenant_storage_root


@dataclass(frozen=True)
class StoredFileResult:
    relative_path: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    storage_mode: str
    provider: str


def _safe_segment(segment: str, field_name: str) -> str:
    clean = str(segment or "").strip().strip("/")
    if not clean or "/" in clean or "\\" in clean or ".." in clean:
        raise ValidationError(f"Invalid tenant storage segment for {field_name}.")
    return clean


def _active_storage_adapter():
    provider = get_active_file_storage_provider()
    adapter = CloudinaryAdapter() if provider == "cloudinary" else AzureBlobAdapter()
    return provider, adapter, adapter.get_status()


def _cloudinary_signature(params: dict[str, str], api_secret: str) -> str:
    signable = "&".join(f"{k}={params[k]}" for k in sorted(params) if params[k] != "")
    return hashlib.sha256(f"{signable}{api_secret}".encode()).hexdigest()


def _upload_cloudinary_live(
    *,
    company_id: str,
    subdir: str,
    record_id: str,
    ext: str,
    raw_bytes: bytes,
) -> str:
    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
    api_key = os.getenv("CLOUDINARY_API_KEY", "").strip()
    api_secret = os.getenv("CLOUDINARY_API_SECRET", "").strip()
    if not (cloud_name and api_key and api_secret):
        raise RuntimeError("Cloudinary credentials missing for live upload.")

    public_id = f"crm/{company_id}/{subdir}/{record_id}/{uuid4().hex}"
    timestamp = str(int(time.time()))
    params_to_sign = {
        "public_id": public_id,
        "timestamp": timestamp,
        "type": "authenticated",
    }
    signature = _cloudinary_signature(params_to_sign, api_secret)

    boundary = f"----CRMCloudinaryBoundary{uuid4().hex}"
    fields = {
        "api_key": api_key,
        "public_id": public_id,
        "timestamp": timestamp,
        "type": "authenticated",
        "signature": signature,
        "signature_algorithm": "sha256",
    }
    chunks: list[bytes] = []
    for key, val in fields.items():
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                f"{val}\r\n"
            ).encode()
        )
    filename = f"asset{ext}"
    chunks.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
    )
    chunks.append(raw_bytes)
    chunks.append(f"\r\n--{boundary}--\r\n".encode())
    body = b"".join(chunks)

    url = f"https://api.cloudinary.com/v1_1/{urllib.parse.quote(cloud_name)}/raw/upload"
    if not url.startswith("https://"):
        raise ValueError("Only HTTPS Cloudinary API endpoints are allowed.")
    req = urllib.request.Request(  # noqa: S310
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
        parsed = json.loads(resp.read().decode("utf-8"))
    return str(parsed.get("public_id") or public_id)


def _assert_company_path(company_id: str, relative_path: str) -> None:
    cid = str(company_id or "").strip()
    if not cid or not relative_path:
        raise PermissionError("Cross-tenant file access blocked.")
    if not (
        relative_path.startswith(f"{cid}/")
        or relative_path.startswith(f"crm/{cid}/")
    ):
        raise PermissionError("Cross-tenant file access blocked.")


def upload(
    *,
    company_id: str,
    subdir: str,
    record_id: str,
    filename: str,
    raw_bytes: bytes,
    content_type: str = "application/octet-stream",
) -> StoredFileResult:
    """Persist validated binary bytes privately under a tenant prefix via active provider."""
    if not raw_bytes:
        raise ValidationError("Uploaded file is empty.")
    cid = _safe_segment(str(company_id), "company_id")
    safe_sub = _safe_segment(subdir, "subdir")
    safe_rec = _safe_segment(str(record_id), "record_id")
    ext = Path(filename or "asset.bin").suffix.lower() or ".bin"
    safe_original = Path(filename or f"asset{ext}").name[:255]
    digest = hashlib.sha256(raw_bytes).hexdigest()

    provider, _adapter, status = _active_storage_adapter()
    storage_mode = status.effective_mode

    if storage_mode == IntegrationMode.LIVE.value:
        if provider == "cloudinary":
            rel_path = _upload_cloudinary_live(
                company_id=cid,
                subdir=safe_sub,
                record_id=safe_rec,
                ext=ext,
                raw_bytes=raw_bytes,
            )
            return StoredFileResult(
                relative_path=rel_path,
                original_filename=safe_original,
                content_type=content_type,
                size_bytes=len(raw_bytes),
                sha256=digest,
                storage_mode=storage_mode,
                provider=provider,
            )
        raise RuntimeError("Azure Blob live storage requires provisioned credentials.")

    tenant_root = get_tenant_storage_root(cid)
    target_dir = tenant_root / safe_sub / safe_rec
    target_dir.mkdir(parents=True, exist_ok=True)
    blob_name = f"{uuid4()}{ext}"
    target_file = (target_dir / blob_name).resolve()
    if tenant_root not in target_file.parents:
        raise ValidationError("Invalid tenant storage path.")
    target_file.write_bytes(raw_bytes)

    rel_path = f"{cid}/{safe_sub}/{safe_rec}/{blob_name}"
    return StoredFileResult(
        relative_path=rel_path,
        original_filename=safe_original,
        content_type=content_type,
        size_bytes=len(raw_bytes),
        sha256=digest,
        storage_mode=storage_mode,
        provider=provider,
    )


def get_url(
    *,
    company_id: str,
    relative_path: str,
    record_id: str = "",
    user_id: str = "",
    salt: str = "crm-private-download",
    max_age_seconds: int = 300,
) -> str:
    """Issue a short-lived signed access token/URL after strict tenant prefix validation."""
    _assert_company_path(str(company_id), relative_path)
    provider, _adapter, status = _active_storage_adapter()
    if (
        provider == "cloudinary"
        and status.effective_mode == IntegrationMode.LIVE.value
        and relative_path.startswith(f"crm/{company_id}/")
    ):
        cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
        expires_at = int(time.time()) + max_age_seconds
        api_secret = os.getenv("CLOUDINARY_API_SECRET", "").strip()
        sig = _cloudinary_signature(
            {"expires_at": str(expires_at), "public_id": relative_path}, api_secret
        )
        return (
            f"https://res.cloudinary.com/{urllib.parse.quote(cloud_name)}/raw/authenticated/"
            f"{relative_path}?expires_at={expires_at}&signature={sig}"
        )

    signer = TimestampSigner(salt=salt)
    target_rec = str(record_id or relative_path)
    return signer.sign(f"{company_id}:{target_rec}:{user_id}")


def verify_download_token(
    token: str,
    *,
    company_id: str,
    record_id: str,
    user_id: str,
    salt: str = "crm-private-download",
    max_age_seconds: int = 300,
) -> bool:
    signer = TimestampSigner(salt=salt)
    try:
        value = signer.unsign(token, max_age=max_age_seconds)
    except (BadSignature, SignatureExpired):
        return False
    return value == f"{company_id}:{record_id}:{user_id}"


def read(*, company_id: str, subdir: str = "", relative_path: str) -> bytes:
    """Read private tenant bytes verifying company_id ownership and path boundaries."""
    _assert_company_path(str(company_id), relative_path)
    cid = str(company_id)
    if subdir:
        expected_sub = f"{cid}/{subdir}/"
        if not relative_path.startswith(expected_sub):
            raise PermissionError(f"Cross-tenant {subdir} read blocked.")
    tenant_root = get_tenant_storage_root(cid)
    inner = relative_path[len(f"{cid}/") :]
    target = (tenant_root / inner).resolve()
    if tenant_root not in target.parents or not target.exists():
        raise FileNotFoundError("Stored private file not found.")
    return target.read_bytes()


def delete(*, company_id: str, relative_path: str) -> bool:
    """Delete a tenant-scoped private file safely after prefix and path verification."""
    if not relative_path:
        return False
    _assert_company_path(str(company_id), relative_path)
    provider, _adapter, status = _active_storage_adapter()
    if (
        provider == "cloudinary"
        and status.effective_mode == IntegrationMode.LIVE.value
        and relative_path.startswith(f"crm/{company_id}/")
    ):
        cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
        api_key = os.getenv("CLOUDINARY_API_KEY", "").strip()
        api_secret = os.getenv("CLOUDINARY_API_SECRET", "").strip()
        timestamp = str(int(time.time()))
        sig = _cloudinary_signature(
            {"public_id": relative_path, "timestamp": timestamp}, api_secret
        )
        payload = urllib.parse.urlencode(
            {
                "public_id": relative_path,
                "timestamp": timestamp,
                "api_key": api_key,
                "signature": sig,
                "signature_algorithm": "sha256",
            }
        ).encode()
        url = f"https://api.cloudinary.com/v1_1/{urllib.parse.quote(cloud_name)}/raw/destroy"
        req = urllib.request.Request(url, data=payload, method="POST")  # noqa: S310
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
            parsed = json.loads(resp.read().decode("utf-8"))
        return parsed.get("result") in {"ok", "not found"}

    tenant_root = get_tenant_storage_root(company_id)
    inner = relative_path[len(f"{company_id}/") :]
    target = (tenant_root / inner).resolve()
    if tenant_root not in target.parents:
        raise ValidationError("Invalid tenant storage deletion path.")
    if target.exists() and target.is_file():
        target.unlink()
        return True
    return False
