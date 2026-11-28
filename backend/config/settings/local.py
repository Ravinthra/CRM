"""Local development settings."""

from .base import *  # noqa: F403
from .base import BASE_DIR, env_bool

DEBUG = env_bool("DJANGO_DEBUG", default=True)
ALLOW_EPHEMERAL_DEV_KEYS = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

# Explicit opt-in SQLite fallback ONLY for local offline dev when MySQL 8 is not yet installed.
# Never enabled implicitly or in staging/production.
if env_bool("ALLOW_SQLITE_FALLBACK", default=False):
    DATABASES = {  # noqa: F405
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.local.sqlite3",
        }
    }
    DB_FALLBACK_ACTIVE = True
