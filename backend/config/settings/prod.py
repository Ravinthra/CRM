"""Production settings extending hardened staging invariants."""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured

from .staging import *  # noqa: F403
from .staging import CORS_ALLOWED_ORIGINS

if any("localhost" in origin or "127.0.0.1" in origin for origin in CORS_ALLOWED_ORIGINS):
    raise ImproperlyConfigured(
        "Production CORS_ALLOWED_ORIGINS must not permit localhost or 127.0.0.1."
    )
