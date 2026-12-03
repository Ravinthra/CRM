# Security Audit Remediation Tracker (`SECURITY_AUDIT_REMEDIATION.md`)

**Last Updated:** 2026-12-03 (Phase 7 — Azure PostgreSQL B1MS, 8 GB Linux Host & Hardened CI/CD)  
**Sources:**
1. Merged GitHub PR #1 (`Feature/phase-4-chatbot-messaging`, review commit `7bcb7bac8c`)
2. Repository Audit Report (`docs/CRM_FULL_AUDIT_REPORT.md`, commit `fe2d53a`)

---

## 1. PR #1 Mandatory Remediation Findings (Verified Against `main` @ `65ea0e9`)

| ID | Severity | Finding | Current Code Evidence (`65ea0e9`) | Required Remediation | Target Phase | Status |
|---|---|---|---|---|---|---|
| **PR1-001** | **P1 (Critical)** | **Fail closed when `WHATSAPP_APP_SECRET` is missing** | Fixed in `backend/config/settings/base.py`, `staging.py`, `apps/chatbot/service.py`, `apps/chatbot/views.py`. | Removed fallback default; webhook GET/POST fail closed (403) on empty/missing/placeholder secrets; staging fails startup if `WHATSAPP_MODE=live` with weak secret. Verified by `test_phase1_security_remediation.py`. | Phase 1 | `verified` |
| **PR1-002** | **P1 (High)** | **Require explicit job selection for chatbot applications** | Fixed in `backend/apps/chatbot/service.py` (`_sync_candidate_and_application`). | Removed auto-selection of newest open job; missing/closed/cross-tenant job creates `Candidate` + `TalentPoolEntry` with `application=None`. Verified by `test_phase1_security_remediation.py`. | Phase 1 | `verified` |
| **PR1-003** | **P2 (Medium)** | **Verify identity before status lookup** | Fixed in `backend/apps/chatbot/service.py` (`COLLECT_IDENTITY`, `status_check`). | Removed unauthenticated `identity_verified=True` and email+phone status lookup; requires authenticated Candidate Portal JWT session. Verified by `test_phase1_security_remediation.py`. | Phase 1 | `verified` |
| **PR1-004** | **P1 (Critical)** | **Encrypt candidate email at rest** | Fixed in `apps/candidates/models.py`, `migrations/0004_encrypt_candidate_email.py`, `apps/core/crypto.py`, `apps/chatbot/service.py`, `apps/jobs/services.py`, `apps/privacy/services.py`. | Encrypted `email_encrypted` + tenant-scoped `email_hmac` blind index + `email_masked`; removed plaintext `email` column & redacted raw email from `collected_data_json` and `Candidate.__str__`. Verified by `test_phase1_security_remediation.py`. | Phase 1 | `verified` |

---

## 2. Additional Audit Findings from `CRM_FULL_AUDIT_REPORT.md`

| ID | Severity | Finding | Current Status (`65ea0e9`) | Target Phase |
|---|---|---|---|---|
| **CRM-001** | Critical | Plaintext OTP sent by email & stored in metadata (`accounts/services.py`, `offers/services.py`) | **VERIFIED** — Removed `EmailOTPChallenge`, `OfferOTPChallenge`, `EmailSMTPAdapter`, and `MSG91Adapter`. Implemented `py_webauthn` + `@simplewebauthn/browser` passkeys, `pyotp` + `qrcode` authenticator backup, Argon2/bcrypt passwords, direct 24h setup codes (`SetupCodeChallenge`), passkey offer confirmation (time/device/IP), `BrevoEmailAdapter` links-only guard, and recursive `dispatch_message` rejection (`ValueError`) on OTPs/setup codes/passwords (`test_phase1_tenant_rbac_auth.py`, `test_phase1_security_remediation.py`, `test_phase9_offers_onboarding.py`, `Phase2PasskeyAuth.test.tsx`). | Phase 2 |
| **CRM-002** | High | `TEST_OUTBOX` & `MOCK_MAILBOX_FILE` in `core/messaging.py` retain unredacted sensitive fields | **VERIFIED** — `redact_sensitive_payload` + masked recipient applied in `core/messaging.py`. | Phase 1 |
| **CRM-003** | High | CI MySQL `crm_app` cannot create `test_crm_db` | **VERIFIED** — Superseded by `postgres:16` CI service (`crm_migrate`) in Phase 3/4 and Azure deploy separation in Phase 7. | Phase 3 / 4 / 7 |
| **CRM-004** | High | `infra/azure/staging.bicep` provisions MySQL instead of PostgreSQL | **VERIFIED** — Replaced Azure MySQL & Redis Bicep + Celery Container Apps with `Microsoft.DBforPostgreSQL/flexibleServers` (`Standard_B1ms`, `32 GB`, PostgreSQL `16`, TLS enforced) + 8 GB Azure Linux VM (`Standard_B2ms`), `infra/azure/docker-compose.prod.yml`, `nginx.prod.conf`, and PostgreSQL `pg_dump`/`pg_restore` backup drills; removed leftover `infra/mysql/`. | Phase 7 |
| **CRM-005** | High | `judge0.py` URL SSRF validation does not resolve DNS or block all private/reserved IP ranges | **VERIFIED** — DNS resolution + `ipaddress` checks added in `assessments/judge0.py`. | Phase 1 |
| **CRM-006** | High | `docker-compose.yml` has fallback DB credentials | **VERIFIED** — Removed local MySQL/Redis fallback DB creds from `docker-compose.yml` (Phase 4) and enforced fail-closed required env secrets in `infra/azure/docker-compose.prod.yml` (Phase 7). | Phase 4 / 7 |
| **CRM-007** | Medium | Feature branches vs `main` alignment | **MITIGATED** — `main` (`65ea0e9`) is up to date with Phase 0–11 work; verify full baseline test pass. | Phase 0 |
| **CRM-008** | Medium | Frontend JWTs stored in `sessionStorage` (`frontend/src/lib/api.ts`) | **MITIGATED / VERIFIED** — Evaluated `HttpOnly` cookie model vs. SimpleJWT Bearer tokens (`ADR-021`, `docs/SECURITY.md`); enforced `15 min` access TTL, `ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True`, logout blacklisting, React XSS-safe rendering, strict CORS/CSP/attachment headers, and replay-rejection regression test `test_jwt_refresh_rotation_replay_and_logout_blacklist`. | Phase 2 |
| **CRM-009** | Medium | `X-Forwarded-For` trusted without trusted-proxy parsing (`tenants/services.py`, `offers/services.py`) | **VERIFIED** — `TRUSTED_PROXY_IPS` right-most untrusted hop parsing centralized in `tenants/services.py` and shared by `offers/services.py`. | Phase 1 |
| **CRM-010** | Medium | `core/adapters.py` marks integration live on env presence without connectivity check | **MITIGATED (HONEST MODE REPORTING)** — Adapters fail closed to `mock` if any credential contains placeholder markers; readiness & runbooks explicitly validate live endpoints before activation (`verify_staging_readiness`). | Phase 4 / 7 |
