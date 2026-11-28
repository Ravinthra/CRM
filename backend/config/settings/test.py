"""Automated test settings."""

from .base import *  # noqa: F403
from .base import env_bool

DEBUG = False
TESTING_MODE = True
ALLOW_EPHEMERAL_DEV_KEYS = True
SECRET_KEY = "test-suite-ephemeral-secret-key-do-not-use-in-production"  # noqa: S105
OTP_HASH_SECRET = "test-suite-otp-hmac-secret-value"  # noqa: S105

# CI with MySQL service sets TEST_USE_MYSQL=true; local offline runs use SQLite fallback.
if not env_bool("TEST_USE_MYSQL", default=False):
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
