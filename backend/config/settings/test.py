"""Automated test settings."""

import os

from .base import *  # noqa: F403
from .base import env_bool, parse_database_url

DEBUG = False
TESTING_MODE = True
ALLOW_EPHEMERAL_DEV_KEYS = True
SECRET_KEY = "test-suite-ephemeral-secret-key-do-not-use-in-production"  # noqa: S105
OTP_HASH_SECRET = "test-suite-otp-hmac-secret-value"  # noqa: S105

# CI and live PostgreSQL verification set TEST_USE_POSTGRES=true (with DATABASE_URL or TEST_PG_*).
# Legacy TEST_USE_MYSQL=true remains only as a temporary Phase 3 rollback toggle.
if env_bool("TEST_USE_POSTGRES", default=False):
    pg_url = (os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL") or "").strip()
    if pg_url.lower().startswith(("postgres://", "postgresql://")):
        DATABASES = {  # noqa: F405
            "default": parse_database_url(
                pg_url,
                ssl_mode=os.getenv("TEST_PG_SSL_MODE", os.getenv("DB_SSL_MODE", "")),
                ssl_ca=os.getenv("DB_SSL_CA", ""),
            )
        }
    else:
        raw_port = os.getenv("TEST_PG_PORT") or os.getenv("PGPORT") or os.getenv("DB_PORT", "5432")
        pg_port = "5432" if raw_port.strip() in {"", "3306", "3307"} else raw_port.strip()
        pg_ssl_mode = (os.getenv("TEST_PG_SSL_MODE") or os.getenv("DB_SSL_MODE") or "").strip()
        options = {"sslmode": pg_ssl_mode} if pg_ssl_mode else {}
        DATABASES = {  # noqa: F405
            "default": {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": (
                    os.getenv("TEST_PG_NAME")
                    or os.getenv("PGDATABASE")
                    or os.getenv("DB_NAME", "crm_db")
                ),
                "USER": (
                    os.getenv("TEST_PG_USER")
                    or os.getenv("PGUSER")
                    or os.getenv("DB_USER", "crm_admin")
                ),
                "PASSWORD": (
                    os.getenv("TEST_PG_PASSWORD")
                    if os.getenv("TEST_PG_PASSWORD") is not None
                    else (os.getenv("PGPASSWORD") or os.getenv("DB_PASSWORD", ""))
                ),
                "HOST": (
                    os.getenv("TEST_PG_HOST")
                    or os.getenv("PGHOST")
                    or os.getenv("DB_HOST", "127.0.0.1")
                ),
                "PORT": pg_port,
                "CONN_MAX_AGE": 0,
                "OPTIONS": options,
            }
        }
    DB_FALLBACK_ACTIVE = False
elif not env_bool("TEST_USE_MYSQL", default=False):
    DATABASES = {  # noqa: F405
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    }
    DB_FALLBACK_ACTIVE = True

if not env_bool("TEST_USE_REDIS", default=False):
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True
