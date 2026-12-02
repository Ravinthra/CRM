"""Cryptographic helpers: PII field encryption, OTP hashing, and +91 phone normalization."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ValidationError

INDIAN_PHONE_RE = re.compile(r"^\+91\d{10}$")


def normalize_indian_phone(raw_phone: str) -> str:
    """Normalize Indian mobile numbers into strict +91XXXXXXXXXX format."""
    cleaned = re.sub(r"[\s\-().]", "", (raw_phone or "").strip())
    if not cleaned:
        raise ValidationError("Phone number is required.")

    if cleaned.startswith("+91"):
        candidate = cleaned
    elif cleaned.startswith("91") and len(cleaned) == 12 and cleaned.isdigit():
        candidate = f"+{cleaned}"
    elif cleaned.startswith("0") and len(cleaned) == 11 and cleaned[1:].isdigit():
        candidate = f"+91{cleaned[1:]}"
    elif len(cleaned) == 10 and cleaned.isdigit():
        candidate = f"+91{cleaned}"
    else:
        raise ValidationError("Phone number must be a valid 10-digit Indian mobile (+91).")

    if not INDIAN_PHONE_RE.match(candidate):
        raise ValidationError("Phone number must match +91XXXXXXXXXX.")
    return candidate


def mask_phone(normalized_phone: str) -> str:
    """Return a masked display string preserving only +91 and last 4 digits."""
    if len(normalized_phone) < 4:
        return "****"
    return f"+91******{normalized_phone[-4:]}"


def _get_fernet() -> Fernet:
    raw_key = getattr(settings, "FIELD_ENCRYPTION_KEY", "")
    if raw_key and "replace-with-" not in raw_key:
        try:
            return Fernet(raw_key.encode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("Invalid FIELD_ENCRYPTION_KEY format; must be 32-byte urlsafe base64.") from exc  # noqa: E501

    if getattr(settings, "DEBUG", False) or getattr(settings, "ALLOW_EPHEMERAL_DEV_KEYS", False):
        digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))

    raise RuntimeError("FIELD_ENCRYPTION_KEY must be configured outside local/test environments.")


def encrypt_pii(plaintext: str) -> str:
    """Encrypt sensitive PII text with authenticated symmetric encryption (Fernet)."""
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_pii(ciphertext: str) -> str:
    """Decrypt sensitive PII text previously encrypted with encrypt_pii."""
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Failed to decrypt PII value: invalid encryption key or token.") from exc  # noqa: E501


def hash_otp(otp_code: str, salt: str) -> str:
    """Return an HMAC-SHA256 hex digest of an OTP code scoped by challenge salt."""
    secret = getattr(settings, "OTP_HASH_SECRET", settings.SECRET_KEY).encode("utf-8")
    msg = f"{salt}:{otp_code}".encode()
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def verify_otp_hash(otp_code: str, salt: str, expected_hash: str) -> bool:
    """Verify an OTP in constant time without ever storing plaintext OTPs."""
    actual = hash_otp(otp_code, salt)
    return hmac.compare_digest(actual, expected_hash)


def compute_phone_hmac(company_id: str, normalized_phone: str) -> str:
    """Compute a tenant-scoped HMAC-SHA256 digest for duplicate +91 phone detection."""
    secret = getattr(settings, "OTP_HASH_SECRET", settings.SECRET_KEY).encode("utf-8")
    msg = f"{company_id}:phone:{normalized_phone}".encode()
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def normalize_email(raw_email: str) -> str:
    """Normalize an email address for deterministic hashing and encryption."""
    return (raw_email or "").strip().lower()


def mask_email(raw_email: str) -> str:
    """Return a masked display string preserving only the first 1-2 chars and domain."""
    email = normalize_email(raw_email)
    local, sep, domain = email.partition("@")
    if not sep or not local or not domain:
        return "***"
    prefix = local[:2] if len(local) > 2 else local[:1]
    return f"{prefix}***@{domain}"


def compute_email_hmac(company_id: str, raw_email: str) -> str:
    """Compute a tenant-scoped keyed HMAC-SHA256 blind index for candidate email lookup."""
    normalized = normalize_email(raw_email)
    if not normalized:
        return ""
    secret = getattr(settings, "OTP_HASH_SECRET", settings.SECRET_KEY).encode("utf-8")
    msg = f"{company_id}:email:{normalized}".encode()
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()
