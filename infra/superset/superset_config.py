"""Apache Superset configuration for Recruitment & Staffing CRM (Phase 5).

Security & compliance guardrails (AGENTS.md §9):
- Reads strictly from live PostgreSQL via `crm_report` (`v_report_*` views only).
- No Redis/Celery runtime dependency (`SimpleCache` with 300s / 5-minute TTL).
- Disables SQL Lab and file/CSV uploads for non-admin analysts (`AnalystReadOnly`).
- Enables Superset Embedded SDK guest-token RLS enforcement inside the CRM UI.
- Never hardcodes secrets or admin credentials; all secrets come from env vars.
"""

from __future__ import annotations

import os

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]

SQLALCHEMY_DATABASE_URI = os.getenv(
    "SUPERSET_METADATA_DB_URI",
    "sqlite:////app/superset_home/superset_meta.db",
)

ENABLE_PROXY_FIX = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_HTTPONLY = True
WTF_CSRF_ENABLED = True

# Allow CRM portal origins to embed Superset dashboards cleanly via iframe / guest token.
_portal_origins = [
    origin.strip()
    for origin in os.getenv(
        "SUPERSET_ALLOWED_EMBED_ORIGINS",
        os.getenv("CORS_ALLOWED_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173"),
    ).split(",")
    if origin.strip()
]

HTTP_HEADERS = {"X-Frame-Options": "SAMEORIGIN"}
TALISMAN_ENABLED = os.getenv("SUPERSET_TALISMAN_ENABLED", "false").lower() in {
    "1",
    "true",
    "yes",
}
TALISMAN_CONFIG = {
    "content_security_policy": {
        "default-src": ["'self'"],
        "frame-ancestors": ["'self'", *_portal_origins],
    }
}

ENABLE_CORS = True
CORS_OPTIONS = {
    "supports_credentials": True,
    "allow_headers": ["*"],
    "resources": [r"/api/*", r"/superset/guest_token/*"],
    "origins": _portal_origins,
}

# 5-minute (300 second) refresh & cache window — zero Redis required in CRM stack.
CACHE_CONFIG = {
    "CACHE_TYPE": "SimpleCache",
    "CACHE_DEFAULT_TIMEOUT": 300,
}
DATA_CACHE_CONFIG = {
    "CACHE_TYPE": "SimpleCache",
    "CACHE_DEFAULT_TIMEOUT": 300,
}
FILTER_STATE_CACHE_CONFIG = {
    "CACHE_TYPE": "SimpleCache",
    "CACHE_DEFAULT_TIMEOUT": 300,
}
EXPLORE_FORM_DATA_CACHE_CONFIG = {
    "CACHE_TYPE": "SimpleCache",
    "CACHE_DEFAULT_TIMEOUT": 300,
}

SUPERSET_DASHBOARD_PERIODICAL_REFRESH_LIMIT = 300

FEATURE_FLAGS = {
    "EMBEDDED_SUPERSET": True,
    "DASHBOARD_NATIVE_FILTERS": True,
    "DASHBOARD_CROSS_FILTERS": True,
    "ENABLE_TEMPLATE_PROCESSING": False,
    "ALLOW_ADHOC_SUBQUERY": False,
}

GUEST_ROLE_NAME = os.getenv("SUPERSET_GUEST_ROLE_NAME", "CRM_Guest_ReadOnly")
GUEST_TOKEN_JWT_SECRET = os.getenv("SUPERSET_GUEST_JWT_SECRET", SECRET_KEY)
GUEST_TOKEN_JWT_ALGO = "HS256"
GUEST_TOKEN_JWT_EXP_SECONDS = 300
