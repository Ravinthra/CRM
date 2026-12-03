"""Staging and production-hardened settings (never falls back to SQLite)."""

from __future__ import annotations

import os

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import (
    ALLOWED_HOSTS,
    CORS_ALLOWED_ORIGINS,
    CRM_JOB_SECRET,
    DATABASES,
    FIELD_ENCRYPTION_KEY,
    OTP_HASH_SECRET,
    SECRET_KEY,
    env_bool,
)

DEBUG = False
DB_FALLBACK_ACTIVE = False
ALLOW_EPHEMERAL_DEV_KEYS = False

_WEAK_SECRET_MARKERS = ("placeholder", "dev-only", "change-me", "replace-with-")

if (
    not SECRET_KEY
    or len(SECRET_KEY) < 32
    or any(marker in SECRET_KEY for marker in _WEAK_SECRET_MARKERS)
):
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a strong random value (min 32 chars) in staging."
    )

if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "DJANGO_ALLOWED_HOSTS must contain explicit hostnames (no wildcard '*') in staging."
    )

if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured(
        "PostgreSQL (django.db.backends.postgresql) is mandatory in staging/production."
    )

if not FIELD_ENCRYPTION_KEY:
    raise ImproperlyConfigured("FIELD_ENCRYPTION_KEY must be configured cleanly in staging.")
try:
    Fernet(FIELD_ENCRYPTION_KEY.encode("utf-8"))
except Exception as exc:  # noqa: BLE001
    raise ImproperlyConfigured(
        "FIELD_ENCRYPTION_KEY must be a valid 32-byte URL-safe Fernet key."
    ) from exc

if (
    not OTP_HASH_SECRET
    or len(OTP_HASH_SECRET) < 16
    or any(marker in OTP_HASH_SECRET for marker in _WEAK_SECRET_MARKERS)
):
    raise ImproperlyConfigured(
        "OTP_HASH_SECRET (or HMAC_HASH_SECRET) must be a strong non-placeholder secret in staging."
    )

if (
    not CRM_JOB_SECRET
    or len(CRM_JOB_SECRET) < 32
    or any(marker in CRM_JOB_SECRET.lower() for marker in _WEAK_SECRET_MARKERS)
):
    raise ImproperlyConfigured(
        "CRM_JOB_SECRET must be set to a strong random value (min 32 chars) in staging."
    )

if os.getenv("WHATSAPP_MODE", "mock").strip().lower() == "live":
    _wa_secret = os.getenv("WHATSAPP_APP_SECRET", "").strip()
    _wa_verify = os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip()
    if (
        not _wa_secret
        or any(marker in _wa_secret.lower() for marker in _WEAK_SECRET_MARKERS)
        or not _wa_verify
        or any(marker in _wa_verify.lower() for marker in _WEAK_SECRET_MARKERS)
    ):
        raise ImproperlyConfigured(
            "WHATSAPP_APP_SECRET and WHATSAPP_VERIFY_TOKEN must be strong non-placeholder "
            "secrets when WHATSAPP_MODE=live."
        )

# Enforce PostgreSQL TLS (Supabase PostgreSQL / Azure Database for PostgreSQL Flexible Server)
DB_SSL_MODE = os.getenv("DB_SSL_MODE", "").strip() or (
    DATABASES["default"].get("OPTIONS", {}).get("sslmode") or "require"
)
DATABASES["default"].setdefault("OPTIONS", {})["sslmode"] = DB_SSL_MODE
DB_SSL_CA = os.getenv("DB_SSL_CA", "").strip()
if DB_SSL_CA:
    DATABASES["default"]["OPTIONS"]["sslrootcert"] = DB_SSL_CA

CORS_ALLOW_ALL_ORIGINS = False
if not CORS_ALLOWED_ORIGINS:
    raise ImproperlyConfigured("CORS_ALLOWED_ORIGINS must be explicitly configured in staging.")

# Reverse-proxy HTTPS & Transport Hardening (Azure Container Apps / Nginx Ingress)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", default=True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

# WhiteNoise Compressed Manifest Static Files
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# Azure Key Vault & Telemetry Hooks (inspected by /api/v1/system/deployment-readiness/)
AZURE_KEY_VAULT_NAME = os.getenv("AZURE_KEY_VAULT_NAME", "").strip()
APPLICATIONINSIGHTS_CONNECTION_STRING = os.getenv(
    "APPLICATIONINSIGHTS_CONNECTION_STRING", ""
).strip()
