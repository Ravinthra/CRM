"""Phase 1 M1 verification: multi-tenancy, dynamic RBAC, portal isolation, OTP, encryption, exports."""  # noqa: E501

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.accounts.models import ConsentRecord, EmailOTPChallenge, PortalType, User
from apps.core.messaging import TEST_OUTBOX
from apps.rbac.models import Role, RolePermission
from apps.tenants.models import (
    AuditLog,
    Company,
    MessageTemplate,
    Notification,
    TenantExportArtifact,
)
from apps.tenants.services import create_company_with_defaults
from apps.tenants.tasks import export_audit_logs_task, send_notification_task


def _auth_headers(token: str) -> dict[str, str]:
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _login_staff(client, email: str, password: str, company_slug: str = "") -> dict:
    resp = client.post(
        "/api/v1/auth/staff/login/",
        data=json.dumps(
            {"email": email, "password": password, "company_slug": company_slug}
        ),
        content_type="application/json",
    )
    assert resp.status_code == 200, resp.content
    return resp.json()


@pytest.fixture
def dual_tenants(db):
    """Provision two strictly isolated synthetic companies (Company A and Company B)."""
    TEST_OUTBOX.clear()
    call_command("seed_synthetic_data")
    company_a = Company.objects.get(slug="acme-staffing-synth")
    company_b = Company.objects.get(slug="horizon-tech-synth")
    return {
        "company_a": company_a,
        "company_b": company_b,
        "password": "SynthDemo@2026!",
    }


@pytest.mark.django_db
def test_cross_tenant_isolation_api_idor_export_and_celery(client, dual_tenants) -> None:
    company_a = dual_tenants["company_a"]
    company_b = dual_tenants["company_b"]
    pw = dual_tenants["password"]

    admin_a = _login_staff(client, "admin@acme.example.test", pw)
    admin_b = _login_staff(client, "admin@horizon.example.test", pw)
    headers_a = _auth_headers(admin_a["access"])
    headers_b = _auth_headers(admin_b["access"])

    # Create Company B template and verify Company A cannot list, read, edit, or delete it
    tpl_b_resp = client.post(
        "/api/v1/templates/",
        data=json.dumps(
            {
                "channel": "email",
                "code": "horizon_only_tpl",
                "name": "Horizon Secret Template",
                "language": "en",
                "subject": "Horizon Confidential",
                "body": "Secret Horizon Body",
            }
        ),
        content_type="application/json",
        **headers_b,
    )
    assert tpl_b_resp.status_code == 201
    tpl_b_id = tpl_b_resp.json()["id"]

    list_a = client.get("/api/v1/templates/", **headers_a).json()
    assert all(item["code"] != "horizon_only_tpl" for item in list_a)

    assert client.get(f"/api/v1/templates/{tpl_b_id}/", **headers_a).status_code == 404
    assert (
        client.patch(
            f"/api/v1/templates/{tpl_b_id}/",
            data=json.dumps({"name": "Tampered"}),
            content_type="application/json",
            **headers_a,
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/templates/{tpl_b_id}/", **headers_a).status_code == 404

    # Company A cannot read or mutate Company B users or roles
    user_b = User.objects.get(company=company_b, email="recruiter@horizon.example.test")
    assert client.get(f"/api/v1/users/{user_b.id}/", **headers_a).status_code == 404

    users_a = client.get("/api/v1/users/", **headers_a).json()
    assert all("horizon.example.test" not in u["email"] for u in users_a)

    role_b = Role.objects.get(company=company_b, name="Recruiter")
    assert (
        client.put(
            f"/api/v1/rbac/roles/{role_b.id}/permissions/",
            data=json.dumps({"assignments": []}),
            content_type="application/json",
            **headers_a,
        ).status_code
        == 404
    )

    # Cross-tenant role assignment attempt must be rejected with 400
    cross_role_user = client.post(
        "/api/v1/users/",
        data=json.dumps(
            {
                "email": "new.staff@acme.example.test",
                "full_name": "New Acme Staff",
                "portal_type": "staff",
                "password": "StrongPassword#2026",
                "role_ids": [str(role_b.id)],
            }
        ),
        content_type="application/json",
        **headers_a,
    )
    assert cross_role_user.status_code == 400

    # Spoofing company_id on Company PATCH cannot reassign or read Company B
    patch_company = client.patch(
        "/api/v1/company/",
        data=json.dumps({"id": str(company_b.id), "name": "Acme Staffing Updated"}),
        content_type="application/json",
        **headers_a,
    )
    assert patch_company.status_code == 200
    assert patch_company.json()["id"] == str(company_a.id)
    company_b.refresh_from_db()
    assert company_b.name == "Horizon Tech Hiring Demo (Synthetic)"

    # Audit CSV export strictly returns Company A rows only
    csv_resp = client.get("/api/v1/audit-logs/export/", **headers_a)
    assert csv_resp.status_code == 200
    csv_text = csv_resp.content.decode("utf-8")
    assert "admin@acme.example.test" in csv_text
    assert "horizon.example.test" not in csv_text
    assert str(company_b.id) not in csv_text

    # Background Celery export artifact is isolated under Company A and blocked from Company B
    async_resp = client.post("/api/v1/audit-logs/export-async/", **headers_a)
    assert async_resp.status_code == 202
    export_id = async_resp.json()["id"]
    assert client.get(f"/api/v1/exports/{export_id}/download/", **headers_a).status_code == 200
    assert client.get(f"/api/v1/exports/{export_id}/download/", **headers_b).status_code == 404

    # Direct Celery task tenant mismatch protection
    artifact = TenantExportArtifact.objects.get(id=export_id)
    with pytest.raises(PermissionError):
        export_audit_logs_task.apply(
            kwargs={
                "company_id": str(company_b.id),
                "requested_by_user_id": str(artifact.requested_by_id),
                "export_id": str(artifact.id),
            }
        ).get()

    notif_a = Notification.objects.filter(company=company_a).first()
    assert notif_a is not None
    with pytest.raises(PermissionError):
        send_notification_task.apply(
            kwargs={"company_id": str(company_b.id), "notification_id": str(notif_a.id)}
        ).get()


@pytest.mark.django_db
def test_dynamic_rbac_role_matrix_and_live_db_mutation(client, dual_tenants) -> None:
    company_a = dual_tenants["company_a"]
    pw = dual_tenants["password"]

    admin_tok = _login_staff(client, "admin@acme.example.test", pw)
    hr_tok = _login_staff(client, "hrmanager@acme.example.test", pw)
    recruiter_tok = _login_staff(client, "recruiter@acme.example.test", pw)
    interviewer_tok = _login_staff(client, "interviewer@acme.example.test", pw)
    mgmt_tok = _login_staff(client, "management@acme.example.test", pw)

    # Admin: full access
    assert client.get("/api/v1/users/", **_auth_headers(admin_tok["access"])).status_code == 200
    assert (
        client.get("/api/v1/audit-logs/", **_auth_headers(admin_tok["access"])).status_code == 200
    )

    # HR Manager: read users/settings, cannot create user, can read/create templates & audit logs
    assert client.get("/api/v1/users/", **_auth_headers(hr_tok["access"])).status_code == 200
    assert (
        client.post(
            "/api/v1/users/",
            data=json.dumps({"email": "x@acme.example.test", "full_name": "X"}),
            content_type="application/json",
            **_auth_headers(hr_tok["access"]),
        ).status_code
        == 403
    )
    assert client.get("/api/v1/audit-logs/", **_auth_headers(hr_tok["access"])).status_code == 200

    # Recruiter: read templates ok, create templates denied initially (403), audit logs denied (403)
    assert (
        client.get("/api/v1/templates/", **_auth_headers(recruiter_tok["access"])).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/templates/",
            data=json.dumps(
                {
                    "channel": "sms",
                    "code": "rec_test",
                    "name": "Rec Test",
                    "language": "en",
                    "body": "Hi",
                }
            ),
            content_type="application/json",
            **_auth_headers(recruiter_tok["access"]),
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/audit-logs/", **_auth_headers(recruiter_tok["access"])).status_code
        == 403
    )

    # Interviewer & Management: no access to admin settings, users, templates, or audit logs
    for tok in (interviewer_tok, mgmt_tok):
        assert client.get("/api/v1/users/", **_auth_headers(tok["access"])).status_code == 403
        assert client.get("/api/v1/company/", **_auth_headers(tok["access"])).status_code == 403
        assert client.get("/api/v1/templates/", **_auth_headers(tok["access"])).status_code == 403

    # Prove permissions are NOT hardcoded: dynamically grant templates.create to Recruiter in DB
    recruiter_role = Role.objects.get(company=company_a, name="Recruiter")
    existing_codes = list(
        RolePermission.objects.filter(role=recruiter_role).values_list("permission__code", "scope")
    )
    updated_assignments = [{"permission_code": c, "scope": s} for c, s in existing_codes]
    updated_assignments.append({"permission_code": "templates.create", "scope": "own"})

    grant_resp = client.put(
        f"/api/v1/rbac/roles/{recruiter_role.id}/permissions/",
        data=json.dumps(
            {
                "reason": "Allow recruiters to draft SMS templates",
                "assignments": updated_assignments,
            }
        ),
        content_type="application/json",
        **_auth_headers(admin_tok["access"]),
    )
    assert grant_resp.status_code == 200

    # Immediately allowed without code deploy or re-login
    created = client.post(
        "/api/v1/templates/",
        data=json.dumps(
            {
                "channel": "sms",
                "code": "rec_dynamic_tpl",
                "name": "Rec Dynamic",
                "language": "en",
                "body": "Dynamic permission works",
            }
        ),
        content_type="application/json",
        **_auth_headers(recruiter_tok["access"]),
    )
    assert created.status_code == 201
    assert AuditLog.objects.filter(
        company=company_a,
        action="rbac.role_permissions_updated",
        reason="Allow recruiters to draft SMS templates",
    ).exists()


@pytest.mark.django_db
def test_client_and_candidate_otp_portals_isolation_and_security(client, dual_tenants) -> None:
    company_a = dual_tenants["company_a"]

    # Client OTP request -> hashed in DB, outbox delivers code, verify issues client scope JWT
    TEST_OUTBOX.clear()
    req_client = client.post(
        "/api/v1/auth/client/otp/request/",
        data=json.dumps(
            {"company_slug": company_a.slug, "email": "client@acme.example.test"}
        ),
        content_type="application/json",
    )
    assert req_client.status_code == 200
    assert "otp" not in req_client.json()

    challenge = EmailOTPChallenge.objects.filter(
        company=company_a, email="client@acme.example.test", portal_scope="client"
    ).first()
    assert challenge is not None
    otp_code = TEST_OUTBOX[-1]["metadata"]["otp"]
    assert challenge.otp_hash != otp_code
    assert len(challenge.otp_hash) == 64

    # Wrong OTP increments attempts; max_attempts (5) locks challenge
    for _ in range(5):
        bad = client.post(
            "/api/v1/auth/client/otp/verify/",
            data=json.dumps(
                {
                    "company_slug": company_a.slug,
                    "email": "client@acme.example.test",
                    "otp": "000000" if otp_code != "000000" else "999999",
                }
            ),
            content_type="application/json",
        )
        assert bad.status_code == 401

    # Even right code fails once locked
    locked = client.post(
        "/api/v1/auth/client/otp/verify/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "client@acme.example.test",
                "otp": otp_code,
            }
        ),
        content_type="application/json",
    )
    assert locked.status_code == 401

    # Fresh OTP succeeds and enforces single-use
    TEST_OUTBOX.clear()
    client.post(
        "/api/v1/auth/client/otp/request/",
        data=json.dumps(
            {"company_slug": company_a.slug, "email": "client@acme.example.test"}
        ),
        content_type="application/json",
    )
    fresh_otp = TEST_OUTBOX[-1]["metadata"]["otp"]
    verify_client = client.post(
        "/api/v1/auth/client/otp/verify/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "client@acme.example.test",
                "otp": fresh_otp,
            }
        ),
        content_type="application/json",
    )
    assert verify_client.status_code == 200
    client_token = verify_client.json()["access"]
    assert verify_client.json()["portal_scope"] == "client"

    # Single-use replay rejected
    assert (
        client.post(
            "/api/v1/auth/client/otp/verify/",
            data=json.dumps(
                {
                    "company_slug": company_a.slug,
                    "email": "client@acme.example.test",
                    "otp": fresh_otp,
                }
            ),
            content_type="application/json",
        ).status_code
        == 401
    )

    # Client token accesses client portal only; blocked from staff and candidate routes
    assert (
        client.get("/api/v1/client/portal/summary/", **_auth_headers(client_token)).status_code
        == 200
    )
    for blocked in (
        "/api/v1/candidate/portal/summary/",
        "/api/v1/company/",
        "/api/v1/users/",
        "/api/v1/rbac/roles/",
        "/api/v1/templates/",
        "/api/v1/audit-logs/",
    ):
        assert client.get(blocked, **_auth_headers(client_token)).status_code == 403

    # Candidate OTP requires DPDP consent on first portal login
    TEST_OUTBOX.clear()
    client.post(
        "/api/v1/auth/candidate/otp/request/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "candidate.new@synth-crm.invalid",
                "full_name": "Priya Synth",
                "phone": "9000012345",
            }
        ),
        content_type="application/json",
    )
    cand_otp = TEST_OUTBOX[-1]["metadata"]["otp"]

    no_consent = client.post(
        "/api/v1/auth/candidate/otp/verify/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "candidate.new@synth-crm.invalid",
                "otp": cand_otp,
                "consent_accepted": False,
            }
        ),
        content_type="application/json",
    )
    assert no_consent.status_code == 400

    with_consent = client.post(
        "/api/v1/auth/candidate/otp/verify/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "candidate.new@synth-crm.invalid",
                "otp": cand_otp,
                "consent_accepted": True,
            }
        ),
        content_type="application/json",
    )
    assert with_consent.status_code == 200
    cand_token = with_consent.json()["access"]
    assert (
        client.get("/api/v1/candidate/portal/summary/", **_auth_headers(cand_token)).status_code
        == 200
    )
    assert (
        client.get("/api/v1/client/portal/summary/", **_auth_headers(cand_token)).status_code
        == 403
    )
    assert client.get("/api/v1/users/", **_auth_headers(cand_token)).status_code == 403

    cand_user = User.objects.get(
        company=company_a,
        email="candidate.new@synth-crm.invalid",
        portal_type=PortalType.CANDIDATE,
    )
    assert ConsentRecord.objects.filter(
        company=company_a, user=cand_user, consent_type="data_use", accepted=True
    ).exists()
    # Phone normalized to +91 and encrypted at rest
    assert cand_user.phone_encrypted != "+919000012345"
    assert "9000012345" not in cand_user.phone_encrypted
    assert cand_user.get_phone_decrypted() == "+919000012345"


@pytest.mark.django_db
def test_expired_otp_rejected_super_admin_distinct_and_marketplace_webhook(client, dual_tenants):
    company_a = dual_tenants["company_a"]
    pw = dual_tenants["password"]

    # Expired OTP check
    TEST_OUTBOX.clear()
    client.post(
        "/api/v1/auth/client/otp/request/",
        data=json.dumps(
            {"company_slug": company_a.slug, "email": "client@acme.example.test"}
        ),
        content_type="application/json",
    )
    otp = TEST_OUTBOX[-1]["metadata"]["otp"]
    challenge = EmailOTPChallenge.objects.filter(
        company=company_a, email="client@acme.example.test", consumed_at__isnull=True
    ).first()
    challenge.expires_at = timezone.now() - timedelta(minutes=1)
    challenge.save(update_fields=["expires_at"])

    exp_resp = client.post(
        "/api/v1/auth/client/otp/verify/",
        data=json.dumps(
            {"company_slug": company_a.slug, "email": "client@acme.example.test", "otp": otp}
        ),
        content_type="application/json",
    )
    assert exp_resp.status_code == 401

    # Super Admin is distinct from tenant Admin
    admin_tok = _login_staff(client, "admin@acme.example.test", pw)
    assert (
        client.get(
            "/api/v1/superadmin/companies/", **_auth_headers(admin_tok["access"])
        ).status_code
        == 403
    )

    User.objects.create_superuser(
        email="support.sa@platform.example.test",
        full_name="Platform Support Lead",
        password="SuperAdminPass#2026",
    )
    sa_tok = _login_staff(client, "support.sa@platform.example.test", "SuperAdminPass#2026")
    create_co = client.post(
        "/api/v1/superadmin/companies/",
        data=json.dumps(
            {
                "name": "Delta Hiring Synth",
                "slug": "delta-hiring-synth",
                "company_type": "agency",
                "subscription_plan": "growth",
                "admin_email": "admin@delta.example.test",
                "admin_full_name": "Delta Admin",
                "admin_password": "DeltaAdminPass#2026",
            }
        ),
        content_type="application/json",
        **_auth_headers(sa_tok["access"]),
    )
    assert create_co.status_code == 201

    # Marketplace webhook signature + idempotency
    co, _ = create_company_with_defaults(
        name="Market Co",
        slug="market-co-synth",
        marketplace_subscription_id="sub-ms-001",
    )
    body = json.dumps(
        {
            "delivery_id": "deliv-1001",
            "event_type": "Subscribe",
            "subscription_id": "sub-ms-001",
            "plan_id": "enterprise",
        }
    ).encode("utf-8")

    bad_sig = client.post(
        "/api/v1/webhooks/marketplace/",
        data=body,
        content_type="application/json",
        HTTP_X_MARKETPLACE_SIGNATURE="invalid",
    )
    assert bad_sig.status_code == 401

    good_sig = hmac.new(
        b"test-marketplace-webhook-secret", body, hashlib.sha256
    ).hexdigest()
    ok_hook = client.post(
        "/api/v1/webhooks/marketplace/",
        data=body,
        content_type="application/json",
        HTTP_X_MARKETPLACE_SIGNATURE=f"sha256={good_sig}",
    )
    assert ok_hook.status_code == 200
    assert ok_hook.json()["status"] == "processed"
    co.refresh_from_db()
    assert co.subscription_status == "active"
    assert co.subscription_plan == "enterprise"

    replay_hook = client.post(
        "/api/v1/webhooks/marketplace/",
        data=body,
        content_type="application/json",
        HTTP_X_MARKETPLACE_SIGNATURE=f"sha256={good_sig}",
    )
    assert replay_hook.status_code == 200
    assert replay_hook.json()["status"] == "ignored_duplicate"

    # Cleanup unused MessageTemplate count sanity check
    assert MessageTemplate.objects.filter(company=company_a).exists()
