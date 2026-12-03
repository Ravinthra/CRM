"""Base Django settings for Recruitment & Staffing CRM."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from celery.schedules import crontab
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT = BASE_DIR.parent

load_dotenv(REPO_ROOT / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "dev-only-insecure-placeholder-change-before-staging",
)
DEBUG = env_bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", ["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "django_filters",
    "django_celery_beat",
    # Local Phase 0, Phase 1 & Phase 2 apps
    "apps.core",
    "apps.tenants",
    "apps.accounts",
    "apps.rbac",
    "apps.ai_gateway",
    "apps.candidates",
    "apps.jobs",
    "apps.chatbot",
    "apps.aptitude",
    "apps.interviews",
    "apps.assessments",
    "apps.hiring",
    "apps.offers",
    "apps.analytics",
    "apps.privacy",
]

AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

_LOCAL_DB_HOSTS = {"", "localhost", "127.0.0.1", "::1", "postgres", "db"}


def _is_truthy(val: str) -> bool:
    return val.strip().lower() in {"1", "true", "yes", "on"}


def parse_database_url(
    database_url: str,
    *,
    ssl_mode: str = "",
    ssl_ca: str = "",
    conn_max_age: int | None = None,
    disable_server_side_cursors: bool | None = None,
) -> dict[str, Any]:
    """Parse DATABASE_URL for Supabase/Azure PostgreSQL (PgBouncer 6543) or legacy MySQL."""
    parsed = urlparse(database_url.strip())
    scheme = parsed.scheme.lower()
    qs = parse_qs(parsed.query)

    if scheme in {"postgres", "postgresql", "postgresql+psycopg", "postgresql+psycopg2"}:
        host = parsed.hostname or "127.0.0.1"
        port = str(parsed.port or 5432)
        name = unquote(parsed.path.lstrip("/")) or os.getenv("DB_NAME", "postgres")
        user = unquote(parsed.username or "")
        password = unquote(parsed.password or "")

        is_pooler = (
            port == "6543"
            or any(_is_truthy(v) for v in qs.get("pgbouncer", []))
            or env_bool("DB_TRANSACTION_POOLER", default=False)
        )
        if conn_max_age is not None:
            resolved_conn_max_age = conn_max_age
        elif os.getenv("DB_CONN_MAX_AGE", "").strip():
            resolved_conn_max_age = int(os.getenv("DB_CONN_MAX_AGE", "60"))
        else:
            resolved_conn_max_age = 0 if is_pooler else 60

        if disable_server_side_cursors is not None:
            resolved_disable_cursors = disable_server_side_cursors
        elif os.getenv("DB_DISABLE_SERVER_SIDE_CURSORS", "").strip():
            resolved_disable_cursors = env_bool("DB_DISABLE_SERVER_SIDE_CURSORS", default=False)
        else:
            resolved_disable_cursors = is_pooler

        options: dict[str, Any] = {}
        query_sslmode = (qs.get("sslmode") or [""])[0].strip()
        effective_ssl_mode = query_sslmode or ssl_mode.strip()
        if not effective_ssl_mode and host not in _LOCAL_DB_HOSTS:
            effective_ssl_mode = "require"
        if effective_ssl_mode:
            options["sslmode"] = effective_ssl_mode

        query_sslrootcert = (qs.get("sslrootcert") or [""])[0].strip()
        effective_ssl_ca = query_sslrootcert or ssl_ca.strip()
        if effective_ssl_ca:
            options["sslrootcert"] = effective_ssl_ca

        query_timeout = (qs.get("connect_timeout") or [""])[0].strip()
        env_timeout = os.getenv("DB_CONNECT_TIMEOUT", "").strip()
        if query_timeout or env_timeout:
            options["connect_timeout"] = int(query_timeout or env_timeout)

        cfg: dict[str, Any] = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": name,
            "USER": user,
            "PASSWORD": password,
            "HOST": host,
            "PORT": port,
            "CONN_MAX_AGE": resolved_conn_max_age,
            "CONN_HEALTH_CHECKS": True,
            "OPTIONS": options,
        }
        if resolved_disable_cursors:
            cfg["DISABLE_SERVER_SIDE_CURSORS"] = True
        return cfg

    if scheme in {"mysql", "mysql+pymysql"}:
        return {
            "ENGINE": "django.db.backends.mysql",
            "NAME": unquote(parsed.path.lstrip("/")) or os.getenv("DB_NAME", "crm_db"),
            "USER": unquote(parsed.username or "") or os.getenv("DB_USER", "crm_app"),
            "PASSWORD": unquote(parsed.password or ""),
            "HOST": parsed.hostname or "127.0.0.1",
            "PORT": str(parsed.port or 3306),
            "CONN_MAX_AGE": (
                conn_max_age
                if conn_max_age is not None
                else int(os.getenv("DB_CONN_MAX_AGE", "60"))
            ),
            "OPTIONS": {
                "charset": "utf8mb4",
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
            },
        }

    if scheme in {"sqlite", "sqlite3"}:
        sqlite_name = parsed.path
        if parsed.netloc == ":memory:" or sqlite_name in {"", "/:memory:"}:
            sqlite_name = ":memory:"
        elif sqlite_name.startswith("/") and len(sqlite_name) > 2 and sqlite_name[2] == ":":
            sqlite_name = sqlite_name[1:]
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": sqlite_name,
        }

    raise ValueError(f"Unsupported DATABASE_URL scheme: {parsed.scheme!r}")


def build_database_config() -> dict[str, Any]:
    """Resolve DATABASES['default'] from DATABASE_URL first, else discrete DB_* vars."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    ssl_mode = os.getenv("DB_SSL_MODE", "").strip()
    ssl_ca = os.getenv("DB_SSL_CA", "").strip()
    if database_url:
        return parse_database_url(database_url, ssl_mode=ssl_mode, ssl_ca=ssl_ca)

    engine = (
        os.getenv("DB_ENGINE", "django.db.backends.postgresql").strip()
        or "django.db.backends.postgresql"
    )
    if engine == "django.db.backends.postgresql":
        host = os.getenv("DB_HOST", "127.0.0.1").strip() or "127.0.0.1"
        port = os.getenv("DB_PORT", "5432").strip() or "5432"
        is_pooler = port == "6543" or env_bool("DB_TRANSACTION_POOLER", default=False)
        conn_max_age = (
            int(os.getenv("DB_CONN_MAX_AGE", "60"))
            if os.getenv("DB_CONN_MAX_AGE", "").strip()
            else (0 if is_pooler else 60)
        )
        disable_cursors = (
            env_bool("DB_DISABLE_SERVER_SIDE_CURSORS", default=False)
            if os.getenv("DB_DISABLE_SERVER_SIDE_CURSORS", "").strip()
            else is_pooler
        )
        options: dict[str, Any] = {}
        effective_ssl_mode = ssl_mode
        if not effective_ssl_mode and host not in _LOCAL_DB_HOSTS:
            effective_ssl_mode = "require"
        if effective_ssl_mode:
            options["sslmode"] = effective_ssl_mode
        if ssl_ca:
            options["sslrootcert"] = ssl_ca
        cfg: dict[str, Any] = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "crm_db"),
            "USER": os.getenv("DB_USER", "crm_app"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": host,
            "PORT": port,
            "CONN_MAX_AGE": conn_max_age,
            "CONN_HEALTH_CHECKS": True,
            "OPTIONS": options,
        }
        if disable_cursors:
            cfg["DISABLE_SERVER_SIDE_CURSORS"] = True
        return cfg

    if engine == "django.db.backends.sqlite3":
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.getenv("DB_NAME", str(BASE_DIR / "db.local.sqlite3")),
        }

    return {
        "ENGINE": engine,
        "NAME": os.getenv("DB_NAME", "crm_db"),
        "USER": os.getenv("DB_USER", "crm_app"),
        "PASSWORD": os.getenv("DB_PASSWORD", ""),
        "HOST": os.getenv("DB_HOST", "127.0.0.1"),
        "PORT": os.getenv("DB_PORT", "3306"),
        "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "60")),
        "OPTIONS": {
            "charset": "utf8mb4",
            "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
        },
    }


# Primary Database: PostgreSQL (Supabase PostgreSQL in dev; Azure Database for PostgreSQL in prod)
DATABASES = {
    "default": build_database_config(),
}
DB_FALLBACK_ACTIVE = DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3"

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

WEBAUTHN_RP_ID = os.getenv("WEBAUTHN_RP_ID", "localhost")
WEBAUTHN_RP_NAME = os.getenv("WEBAUTHN_RP_NAME", "Recruitment & Staffing CRM")
WEBAUTHN_ALLOWED_ORIGINS = env_list(
    "WEBAUTHN_ALLOWED_ORIGINS",
    [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
)
PORTAL_BASE_URL = os.getenv("PORTAL_BASE_URL", "http://localhost:5173").rstrip("/")

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# CORS & CSRF
CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS",
    ["http://localhost:5173", "http://127.0.0.1:5173"],
)
CSRF_TRUSTED_ORIGINS = env_list(
    "CSRF_TRUSTED_ORIGINS",
    ["http://localhost:5173", "http://127.0.0.1:5173"],
)

# Django REST Framework
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "apps.accounts.tokens.PortalJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/minute",
        "user": "300/minute",
        "auth_login": "20/minute",
        "auth_register": "15/minute",
        "passkey_auth": "20/minute",
        "setup_redeem": "10/minute",
        "totp_verify": "15/minute",
    },
}

FIELD_ENCRYPTION_KEY = os.getenv("FIELD_ENCRYPTION_KEY", "")
OTP_HASH_SECRET = os.getenv("OTP_HASH_SECRET", SECRET_KEY)
ALLOW_EPHEMERAL_DEV_KEYS = env_bool("ALLOW_EPHEMERAL_DEV_KEYS", default=False)
TESTING_MODE = False
LOCAL_STORAGE_ROOT = BASE_DIR / "local_storage"

# JWT Configuration (active for Staff authentication starting Phase 1)
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.getenv("JWT_ACCESS_TOKEN_MINUTES", "15"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(os.getenv("JWT_REFRESH_TOKEN_DAYS", "7"))),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# Swagger / OpenAPI 3 Configuration (API-First Contract)
SPECTACULAR_SETTINGS = {
    "TITLE": "Recruitment & Staffing CRM API",
    "DESCRIPTION": (
        "Multi-tenant AI-assisted Recruitment & Staffing CRM API. "
        "Every tenant-owned resource is isolated by company_id."
    ),
    "VERSION": "0.1.0-phase0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": r"/api/v[0-9]",
    "ENUM_NAME_OVERRIDES": {
        "PortalTypeEnum": "apps.accounts.models.PortalType.choices",
    },
    "APPEND_COMPONENTS": {
        "securitySchemes": {
            "BearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",
            }
        }
    },
    "SECURITY": [{"BearerAuth": []}],
}

# Celery & Redis
REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", REDIS_URL)
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "redis://127.0.0.1:6379/1")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 240
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", default=False)

# Baseline Security Headers
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
REFERRER_POLICY = "strict-origin-when-cross-origin"

# WhatsApp Business Cloud API Webhook Settings (Phase 4)
# Must fail closed when unset/empty/placeholder; never ship a hardcoded fallback secret.
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")
WHATSAPP_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
TRUSTED_PROXY_IPS = env_list("TRUSTED_PROXY_IPS", [])

# Retention & Privacy Defaults
DEFAULT_RECORDING_RETENTION_DAYS = int(os.getenv("DEFAULT_RECORDING_RETENTION_DAYS", "90"))

# Celery Beat Periodic Automation Schedule (Phases 5-10)
CELERY_BEAT_SCHEDULE = {
    "aptitude-expire-overdue-attempts": {
        "task": "aptitude.expire_overdue_attempts",
        "schedule": crontab(minute="*/15"),
    },
    "interviews-check-no-shows": {
        "task": "interviews.check_no_shows",
        "schedule": crontab(minute="*/15"),
    },
    "offers-process-reminders-and-expiry": {
        "task": "offers.process_reminders_and_expiry",
        "schedule": crontab(minute=5),
    },
    "offers-send-joining-reminders": {
        "task": "offers.send_joining_reminders",
        "schedule": crontab(hour=8, minute=30),
    },
    "analytics-daily-management-summary": {
        "task": "analytics.send_daily_management_summary",
        "schedule": crontab(hour=19, minute=0),
    },
    "privacy-purge-expired-recordings": {
        "task": "privacy.purge_expired_recordings",
        "schedule": crontab(hour=2, minute=15),
    },
}

# Structured Logging Baseline (never emits OTPs, raw secrets, or auth tokens)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "structured": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "structured",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.getenv("DJANGO_LOG_LEVEL", "INFO"),
    },
}
