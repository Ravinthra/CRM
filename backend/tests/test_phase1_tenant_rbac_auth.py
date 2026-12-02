"""Phase 1/2 M1 verification: multi-tenancy, dynamic RBAC, passkey/TOTP/setup-code auth, encryption."""  # noqa: E501

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import timedelta

import pyotp
import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.accounts.models import (
    ConsentRecord,
    PortalType,
    SetupCodeChallenge,
    User,
)
from apps.core.messaging import TEST_OUTBOX, dispatch_message
from apps.hiring.models import ClientOrganization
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
from tests.webauthn_test_helpers import SoftwareWebAuthnAuthenticator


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
                    "channel": "email",
                    "code": "rec_test",
                    "name": "Rec Test",
                    "language": "en",
                    "body": "Portal update link",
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
                "reason": "Allow recruiters to draft email templates",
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
                "channel": "email",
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
        reason="Allow recruiters to draft email templates",
    ).exists()


@pytest.mark.django_db
def test_client_setup_code_candidate_register_passkey_totp_and_portal_isolation(
    client, dual_tenants
) -> None:
    company_a = dual_tenants["company_a"]
    pw = dual_tenants["password"]
    TEST_OUTBOX.clear()

    # Legacy OTP routes must be permanently absent (404)
    for gone in (
        "/api/v1/auth/client/otp/request/",
        "/api/v1/auth/client/otp/verify/",
        "/api/v1/auth/candidate/otp/request/",
        "/api/v1/auth/candidate/otp/verify/",
    ):
        assert client.post(gone, data=json.dumps({}), content_type="application/json").status_code == 404  # noqa: E501

    # SMS and outbound OTP/password messages must be rejected structurally
    with pytest.raises(ValueError):
        dispatch_message(
            company=company_a,
            channel="sms",
            recipient="+919000012345",
            body="Blocked SMS",
        )
    with pytest.raises(ValueError):
        dispatch_message(
            company=company_a,
            channel="email",
            recipient="user@synth-crm.invalid",
            subject="Login",
            body="Your one-time verification code is 123456",
        )

    # Recruiter provisions a Client user -> receives direct 24h setup code + QR (NOT emailed)
    rec_tok = _login_staff(client, "recruiter@acme.example.test", pw)
    h_rec = _auth_headers(rec_tok["access"])
    org = ClientOrganization.objects.create(
        company=company_a,
        name="Direct Setup Client Org",
        contact_email="stakeholder@client.invalid",
    )
    prov = client.post(
        f"/api/v1/hiring/clients/{org.id}/users/",
        data=json.dumps(
            {
                "email": "new.client@synth-crm.invalid",
                "full_name": "New Client Stakeholder",
            }
        ),
        content_type="application/json",
        **h_rec,
    )
    assert prov.status_code == 201, prov.content
    handoff = prov.json()["setup_handoff"]
    assert handoff["expires_in_hours"] == 24
    assert handoff["qr_data_uri"].startswith("data:image/svg+xml;base64,")
    assert len(TEST_OUTBOX) == 0  # Setup code is NEVER emailed/SMS/WhatsApp

    # Client redeems setup code, sets Argon2/bcrypt password, and gets Client Portal JWT
    redeem = client.post(
        "/api/v1/auth/setup/complete/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "new.client@synth-crm.invalid",
                "portal_scope": "client",
                "setup_code": handoff["setup_code"],
                "new_password": "ClientPass#2026Strong",
            }
        ),
        content_type="application/json",
    )
    assert redeem.status_code == 200, redeem.content
    assert redeem.json()["portal_scope"] == "client"
    client_token = redeem.json()["access"]

    # Replay of consumed setup code must fail
    replay = client.post(
        "/api/v1/auth/setup/complete/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "new.client@synth-crm.invalid",
                "portal_scope": "client",
                "setup_code": handoff["setup_code"],
                "new_password": "ClientPass#2026Strong",
            }
        ),
        content_type="application/json",
    )
    assert replay.status_code == 400

    # Client token accesses client portal only; blocked from staff & candidate routes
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

    # Candidate registers with email + password + mandatory DPDP consent
    no_consent = client.post(
        "/api/v1/auth/candidate/register/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "candidate.new@synth-crm.invalid",
                "full_name": "Priya Synth",
                "phone": "9000012345",
                "password": "CandidatePass#2026!",
                "consent_accepted": False,
            }
        ),
        content_type="application/json",
    )
    assert no_consent.status_code == 400

    reg_ok = client.post(
        "/api/v1/auth/candidate/register/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "candidate.new@synth-crm.invalid",
                "full_name": "Priya Synth",
                "phone": "9000012345",
                "password": "CandidatePass#2026!",
                "consent_accepted": True,
            }
        ),
        content_type="application/json",
    )
    assert reg_ok.status_code == 201, reg_ok.content
    cand_token = reg_ok.json()["access"]
    assert reg_ok.json()["portal_scope"] == "candidate"

    # Register a real WebAuthn passkey and sign in with Passkey
    cand_auth_dev = SoftwareWebAuthnAuthenticator()
    reg_opts = client.post(
        "/api/v1/auth/passkey/register/options/",
        **_auth_headers(cand_token),
    )
    assert reg_opts.status_code == 200
    reg_cred = cand_auth_dev.create_registration_credential(reg_opts.json()["options"])
    reg_ver = client.post(
        "/api/v1/auth/passkey/register/verify/",
        data=json.dumps(
            {
                "challenge_id": reg_opts.json()["challenge_id"],
                "credential": reg_cred,
                "device_label": "Candidate Phone Biometric",
            }
        ),
        content_type="application/json",
        **_auth_headers(cand_token),
    )
    assert reg_ver.status_code == 201, reg_ver.content

    login_opts = client.post(
        "/api/v1/auth/passkey/login/options/",
        data=json.dumps(
            {
                "portal_scope": "candidate",
                "company_slug": company_a.slug,
                "email": "candidate.new@synth-crm.invalid",
            }
        ),
        content_type="application/json",
    )
    assert login_opts.status_code == 200
    assert_cred = cand_auth_dev.create_assertion_credential(login_opts.json()["options"])
    pk_login = client.post(
        "/api/v1/auth/passkey/login/verify/",
        data=json.dumps(
            {
                "challenge_id": login_opts.json()["challenge_id"],
                "credential": assert_cred,
            }
        ),
        content_type="application/json",
    )
    assert pk_login.status_code == 200, pk_login.content
    assert pk_login.json()["portal_scope"] == "candidate"

    # Candidate isolated from client & staff routes; phone normalized & encrypted; Argon2 hashed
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
    assert cand_user.password.startswith("argon2$") or cand_user.password.startswith("bcrypt")
    assert ConsentRecord.objects.filter(
        company=company_a, user=cand_user, consent_type="data_use", accepted=True
    ).exists()
    assert cand_user.phone_encrypted != "+919000012345"
    assert "9000012345" not in cand_user.phone_encrypted
    assert cand_user.get_phone_decrypted() == "+919000012345"


@pytest.mark.django_db
def test_staff_setup_totp_mfa_expiry_super_admin_and_marketplace_webhook(client, dual_tenants):
    company_a = dual_tenants["company_a"]
    pw = dual_tenants["password"]

    # Admin creates Staff user without password -> gets 24h direct setup code + QR
    admin_tok = _login_staff(client, "admin@acme.example.test", pw)
    h_adm = _auth_headers(admin_tok["access"])
    rec_role = Role.objects.get(company=company_a, name="Recruiter")
    staff_create = client.post(
        "/api/v1/users/",
        data=json.dumps(
            {
                "email": "mfa.staff@acme.example.test",
                "full_name": "MFA Staff Synth",
                "portal_type": "staff",
                "role_ids": [str(rec_role.id)],
            }
        ),
        content_type="application/json",
        **h_adm,
    )
    assert staff_create.status_code == 201, staff_create.content
    setup_info = staff_create.json()["setup_handoff"]
    assert setup_info["qr_data_uri"].startswith("data:image/svg+xml;base64,")

    # Expired setup code (> 24h) is rejected
    chal = SetupCodeChallenge.objects.get(
        company=company_a, user__email="mfa.staff@acme.example.test"
    )
    chal.expires_at = timezone.now() - timedelta(minutes=1)
    chal.save(update_fields=["expires_at"])
    exp_resp = client.post(
        "/api/v1/auth/setup/complete/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "mfa.staff@acme.example.test",
                "portal_scope": "staff",
                "setup_code": setup_info["setup_code"],
                "new_password": "StaffStrong#2026!",
            }
        ),
        content_type="application/json",
    )
    assert exp_resp.status_code == 400

    # Admin issues fresh setup code -> staff redeems & enables pyotp authenticator backup
    fresh_code = client.post(
        f"/api/v1/users/{staff_create.json()['id']}/setup-code/",
        **h_adm,
    ).json()["setup_code"]
    redeem_ok = client.post(
        "/api/v1/auth/setup/complete/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "mfa.staff@acme.example.test",
                "portal_scope": "staff",
                "setup_code": fresh_code,
                "new_password": "StaffStrong#2026!",
            }
        ),
        content_type="application/json",
    )
    assert redeem_ok.status_code == 200
    s_token = redeem_ok.json()["access"]

    totp_setup = client.post("/api/v1/auth/totp/setup/", **_auth_headers(s_token)).json()
    assert totp_setup["qr_data_uri"].startswith("data:image/svg+xml;base64,")
    totp_code = pyotp.TOTP(totp_setup["manual_secret"]).now()
    confirm = client.post(
        "/api/v1/auth/totp/confirm/",
        data=json.dumps({"code": totp_code}),
        content_type="application/json",
        **_auth_headers(s_token),
    )
    assert confirm.status_code == 200

    # Staff password login now requires MFA second factor (returns mfa_required=True)
    step1 = client.post(
        "/api/v1/auth/staff/login/",
        data=json.dumps(
            {
                "email": "mfa.staff@acme.example.test",
                "password": "StaffStrong#2026!",
                "company_slug": company_a.slug,
            }
        ),
        content_type="application/json",
    ).json()
    assert step1["mfa_required"] is True
    assert "totp" in step1["mfa_methods"]

    step2 = client.post(
        "/api/v1/auth/totp/login/verify/",
        data=json.dumps(
            {
                "mfa_token": step1["mfa_token"],
                "code": pyotp.TOTP(totp_setup["manual_secret"]).now(),
            }
        ),
        content_type="application/json",
    )
    assert step2.status_code == 200
    assert step2.json()["portal_scope"] == "staff"

    # Super Admin is distinct from tenant Admin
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


@pytest.mark.django_db
def test_jwt_refresh_rotation_replay_and_logout_blacklist(client, dual_tenants):
    """CRM-008: verify refresh rotation, replay rejection after rotation, and logout revocation."""
    login_resp = client.post(
        "/api/v1/auth/staff/login/",
        data=json.dumps(
            {
                "email": "recruiter@acme.example.test",
                "password": dual_tenants["password"],
                "company_slug": "acme-staffing-synth",
            }
        ),
        content_type="application/json",
    )
    assert login_resp.status_code == 200, login_resp.content
    tokens_1 = login_resp.json()
    refresh_1 = tokens_1["refresh"]

    # Rotate refresh_1 -> refresh_2
    rot_resp = client.post(
        "/api/v1/auth/token/refresh/",
        data=json.dumps({"refresh": refresh_1}),
        content_type="application/json",
    )
    assert rot_resp.status_code == 200, rot_resp.content
    tokens_2 = rot_resp.json()
    refresh_2 = tokens_2["refresh"]
    assert refresh_2 != refresh_1

    # Replay of rotated refresh_1 must be rejected (401 blacklisted)
    replay_resp = client.post(
        "/api/v1/auth/token/refresh/",
        data=json.dumps({"refresh": refresh_1}),
        content_type="application/json",
    )
    assert replay_resp.status_code == 401

    # Logout blacklists refresh_2 so subsequent refresh attempts fail (401)
    logout_resp = client.post(
        "/api/v1/auth/logout/",
        data=json.dumps({"refresh": refresh_2}),
        content_type="application/json",
        **_auth_headers(tokens_2["access"]),
    )
    assert logout_resp.status_code == 200
    assert logout_resp.json()["detail"] == "Logged out successfully."
    post_logout_refresh = client.post(
        "/api/v1/auth/token/refresh/",
        data=json.dumps({"refresh": refresh_2}),
        content_type="application/json",
    )
    assert post_logout_refresh.status_code == 401
