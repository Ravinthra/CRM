"""Apache Superset guest-token embedding & strict tenant/role RLS builder."""

from __future__ import annotations

import http.cookiejar
import ipaddress
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from apps.accounts.models import PortalType
from apps.analytics.views_sql import ALL_REPORTING_VIEW_NAMES
from apps.core.adapters import IntegrationMode, SupersetAdapter
from apps.hiring.models import ClientUser

logger = logging.getLogger(__name__)

_BLOCKED_METADATA_IPS = {
    ipaddress.ip_address("169.254.169.254"),
    ipaddress.ip_address("100.100.100.200"),
}


def _validate_superset_url(raw_url: str) -> str:
    clean = (raw_url or "").strip().rstrip("/")
    if not clean:
        return ""
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Superset URL must use http:// or https:// with a valid hostname.")
    try:
        addr = ipaddress.ip_address(parsed.hostname)
        if addr in _BLOCKED_METADATA_IPS or addr.is_link_local or addr.is_multicast:
            raise ValueError("Superset URL host points to a restricted network address.")
    except ValueError as exc:
        if "restricted" in str(exc):
            raise
    return clean


def _request_superset_guest_token(
    *,
    base_url: str,
    username: str,
    password: str,
    dashboard_id: str,
    user,
    rls_clauses: list[dict[str, Any]],
) -> str:
    """Exchange service login for short-lived Superset guest token bound to server RLS rules."""
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    login_payload = json.dumps(
        {
            "username": username,
            "password": password,
            "provider": "db",
            "refresh": False,
        }
    ).encode()
    login_req = urllib.request.Request(  # noqa: S310
        f"{base_url}/api/v1/security/login",
        data=login_payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with opener.open(login_req, timeout=10) as resp:  # noqa: S310
        login_data = json.loads(resp.read().decode("utf-8"))
    access_token = str(login_data.get("access_token") or "")
    if not access_token:
        raise RuntimeError("Superset security login returned no access_token.")

    csrf_token = ""
    csrf_req = urllib.request.Request(  # noqa: S310
        f"{base_url}/api/v1/security/csrf_token/",
        headers={"Authorization": f"Bearer {access_token}"},
        method="GET",
    )
    with opener.open(csrf_req, timeout=10) as resp:  # noqa: S310
        csrf_data = json.loads(resp.read().decode("utf-8"))
        csrf_token = str(csrf_data.get("result") or "")

    full_parts = (getattr(user, "full_name", "") or "CRM User").strip().split(None, 1)
    first_name = full_parts[0][:64] if full_parts else "CRM"
    last_name = full_parts[1][:64] if len(full_parts) > 1 else "User"
    guest_body = json.dumps(
        {
            "user": {
                "username": f"crm-{user.id}",
                "first_name": first_name,
                "last_name": last_name,
            },
            "resources": [{"type": "dashboard", "id": dashboard_id}],
            "rls": rls_clauses,
        }
    ).encode()
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {access_token}",
        "Referer": base_url,
    }
    if csrf_token:
        headers["X-CSRFToken"] = csrf_token

    guest_req = urllib.request.Request(  # noqa: S310
        f"{base_url}/api/v1/security/guest_token/",
        data=guest_body,
        headers=headers,
        method="POST",
    )
    with opener.open(guest_req, timeout=10) as resp:  # noqa: S310
        guest_data = json.loads(resp.read().decode("utf-8"))
    token = str(guest_data.get("token") or "")
    if not token:
        raise RuntimeError("Superset guest_token endpoint returned no token.")
    return token


def _compute_server_rls_context(*, user, scope: str) -> dict[str, Any]:
    """Build non-overridable company_id + role/client RLS predicates strictly server-side."""
    company_id = str(user.company_id or "").strip()
    if not company_id:
        raise PermissionError("Tenant company scope is required for Superset reporting.")

    rls_clauses: list[dict[str, str]] = [{"clause": f"company_id = '{company_id}'"}]
    locked_filters: dict[str, Any] = {"company_id": company_id, "scope": scope}

    if user.portal_type == PortalType.CLIENT:
        client_link = (
            ClientUser.objects.filter(company_id=company_id, user=user)
            .select_related("client")
            .first()
        )
        if client_link is None:
            # Fail closed if a client portal user lacks an active ClientUser link.
            rls_clauses.append({"clause": "1 = 0"})
            locked_filters["client_id"] = None
        else:
            cid = str(client_link.client_id)
            locked_filters["client_id"] = cid
            client_dataset_id = os.getenv("SUPERSET_CLIENT_DATASET_ID", "").strip()
            if client_dataset_id.isdigit():
                rls_clauses.append(
                    {"dataset": int(client_dataset_id), "clause": f"client_id = '{cid}'"}
                )
            rls_clauses.append({"clause": "is_agency_job = TRUE"})
            locked_filters["agency_only"] = True
        return {"rls_clauses": rls_clauses, "locked_filters": locked_filters}

    if scope == "own":
        uid = str(user.id)
        locked_filters["recruiter_id"] = uid
        for env_var in (
            "SUPERSET_RECRUITER_DATASET_ID",
            "SUPERSET_PIPELINE_DATASET_ID",
            "SUPERSET_ROUND_SCORES_DATASET_ID",
        ):
            ds_id = os.getenv(env_var, "").strip()
            if ds_id.isdigit():
                rls_clauses.append({"dataset": int(ds_id), "clause": f"recruiter_id = '{uid}'"})

    return {"rls_clauses": rls_clauses, "locked_filters": locked_filters}


def build_superset_embed_payload(*, user, scope: str) -> dict[str, Any]:
    """Assemble honest Superset embed config + guest token bound strictly to user tenant/role."""
    if user.portal_type == PortalType.CANDIDATE:
        raise PermissionError("Candidate portal accounts cannot access BI reporting dashboards.")

    adapter_status = SupersetAdapter().get_status()
    rls_ctx = _compute_server_rls_context(user=user, scope=scope)
    raw_url = os.getenv("SUPERSET_URL", "http://127.0.0.1:8088").strip()
    safe_url = _validate_superset_url(raw_url) or "http://127.0.0.1:8088"

    dashboard_id = (
        os.getenv("SUPERSET_CLIENT_DASHBOARD_ID", "").strip()
        if user.portal_type == PortalType.CLIENT
        else os.getenv("SUPERSET_DASHBOARD_ID", "").strip()
    ) or os.getenv("SUPERSET_DASHBOARD_ID", "").strip()

    effective_mode = adapter_status.effective_mode
    guest_token: str | None = None
    notes = adapter_status.notes

    if effective_mode == IntegrationMode.LIVE.value and dashboard_id:
        username = os.getenv("SUPERSET_GUEST_USERNAME", "").strip()
        password = os.getenv("SUPERSET_GUEST_PASSWORD", "").strip()
        try:
            guest_token = _request_superset_guest_token(
                base_url=safe_url,
                username=username,
                password=password,
                dashboard_id=dashboard_id,
                user=user,
                rls_clauses=rls_ctx["rls_clauses"],
            )
            notes = "Live Superset guest token minted with server-enforced tenant/role RLS."
        except (urllib.error.URLError, RuntimeError, ValueError) as exc:
            logger.warning(
                "Superset live guest-token exchange failed; downgrading to mock: %s", exc
            )
            effective_mode = IntegrationMode.MOCK.value
            guest_token = None
            notes = "Superset server unreachable; displaying live PostgreSQL CRM preview (mock BI)."

    return {
        "mode": effective_mode,
        "configured_mode": adapter_status.configured_mode,
        "superset_url": safe_url,
        "dashboard_id": dashboard_id or "crm-executive-analytics",
        "guest_token": guest_token,
        "refresh_interval_seconds": 300,
        "sql_lab_enabled": False,
        "data_upload_enabled": False,
        "read_only_db_role": "crm_report",
        "rls_enforced": True,
        "rls_clauses": rls_ctx["rls_clauses"],
        "locked_filters": rls_ctx["locked_filters"],
        "reporting_views": list(ALL_REPORTING_VIEW_NAMES),
        "notes": notes,
    }
