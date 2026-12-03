# Threat Model & Security Controls — Recruitment & Staffing CRM

**Last Updated:** 2026-12-03 (Phase 7 — Azure PostgreSQL B1MS, 8 GB Linux VM Firewall & Deployment Separation)  
**Compliance Baseline:** India Digital Personal Data Protection (DPDP) Act, 2023 · OWASP ASVS Level 2 · Brief Sections 3A, 4A, 6.5, 9, 10
**Operations & Rollback Runbook:** [RUNBOOK-STAGING-ROLLBACK.md](file:///d:/Rv/IQ/CRM/docs/RUNBOOK-STAGING-ROLLBACK.md)

---

## 1. Security Boundaries & Trust Zones

1. **Public Internet Zone:** Career pages, job feeds, public application endpoints, WhatsApp Cloud API webhooks, Marketplace webhooks.
   - *Untrusted inputs:* CVs (PDF/DOCX/images), form fields, chatbot messages, webhook payloads.
2. **Candidate Portal Zone (`portal_scope = "candidate"`):** Email + Password registration (Argon2/bcrypt) & Passkey (`py_webauthn` / `@simplewebauthn/browser`) / optional `pyotp` TOTP sessions; restricted strictly to the candidate's own profile, applications, tests, interviews, Passkey-confirmed offers, and onboarding uploads. Zero OTPs.
3. **Client Portal Zone (`portal_scope = "client"`):** Recruiter/Admin-provisioned 24-hour direct setup code (`qrcode` SVG + code handed over directly, never emailed/SMS/WhatsApp'd) onboarding to Password + Passkey + TOTP backup; restricted strictly to the client's own jobs and explicitly recruiter-shared candidate records.
4. **Staff CRM Zone:** Password + Passkey / `pyotp` Authenticator App backup + SimpleJWT (`Admin`, `HR Manager`, `Recruiter`, `Interviewer`, `Management`, `Super Admin`), onboarded via Admin 24-hour direct setup code/QR and enforced via dynamic `role_permissions` and `company_id` tenant scoping.
5. **Async Worker, Database & AI Zone:** Shared AI Gateway, primary **PostgreSQL 16** database tier (`django.db.backends.postgresql` via `DATABASE_URL` with `sslmode=require` on remote Supabase/Azure PostgreSQL; 5 least-privilege DB roles separating `crm_migrate` DDL, `crm_app` DML, and `crm_report` `v_report_*`-only read access), Brevo links-only email adapter, WhatsApp Cloud API inbound-first messaging (`MSG91` SMS removed). Zero Supabase Auth, Storage, Edge Functions, or frontend DB access.
6. **Untrusted Code Execution Zone:** Isolated self-hosted Judge0 worker cluster with no network egress and zero access to Django secrets or CRM database.

---

## 2. Threat Model & Mitigations

| Threat / Risk | Affected Area | Required Control | Verification Phase |
|---|---|---|---|
| **Cross-Tenant Data Leak / IDOR** | All APIs, exports, scheduled jobs, Blob URLs | Mandatory `company_id` scoping on every tenant model, queryset, background task payload, lookup blind index, and storage key prefix; server-side resolution only (never trust browser `company_id`); dual-company automated isolation tests. | Phase 0+, Phase 1 |
| **Privilege Escalation / Broken Access Control** | Staff / Client / Candidate endpoints | Dynamic DB lookup against `roles`, `permissions`, `role_permissions`, `user_roles`; strict portal scope checks separating Client/Candidate portals from staff endpoints; object-level checks (`assigned` for Interviewers, `shared` for Clients). | Phase 1, Phase 2 |
| **Credential / Passkey / Setup Code Abuse (Zero OTP)** | All Portals & Offer Acceptance | Zero email/SMS/WhatsApp OTPs; `dispatch_message` fails closed (`ValueError`) on any OTP, setup code, or password in outbound messages. Passwords hashed with Argon2id / bcrypt (`min_length=10`). WebAuthn passkey challenges are single-use (`300s` TTL) via `py_webauthn`; direct 24-hour setup codes stored HMAC-SHA256 hashed (`max_attempts=5`), single-use, never emailed/messaged. | Phase 2 |
| **JWT Token Theft / Replay / XSS (`CRM-008`)** | Frontend Auth & SimpleJWT API | Short `15 min` access token lifetime, `7 day` refresh token with `ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True`, and `/api/v1/auth/logout/` refresh blacklisting. Tokens kept in per-tab `window.sessionStorage` (never `localStorage`) for decoupled API/Playwright Bearer auth while mitigations block XSS (`OfferLetterPreview.tsx` React JSX instead of `srcDoc`, strict MIME/magic-byte validation, `Content-Disposition: attachment`, CSP headers, strict `CORS_ALLOWED_ORIGINS` & `CSRF_TRUSTED_ORIGINS`). See `ADR-021` for `HttpOnly` cookie evaluation. | Phase 2 |
| **Prompt Injection via Malicious CVs / Chat** | AI Screening, Chatbot, AI Interviews | Centralized `AI Gateway` sanitizes/delimits untrusted candidate text, strips control directives, validates strict JSON schemas, and never grants AI direct DB/action execution authority. | Phase 3, 4, 6 |
| **AI Algorithmic Bias / Discrimination** | AI Screening & Evaluation | Fairness filter strips `gender`, `religion`, `caste`, `age`, `photo`, and `marital_status` prior to model inference; every score persists `reason` + `evidence` + `model_version`; human HR makes all final decisions. | Phase 3, 8 |
| **Malicious File Upload / Stored XSS / SSRF** | CV upload, ID photo, Proctoring clips, Onboarding docs, Judge0 | Strict MIME + magic-byte inspection, file size caps, sanitized filenames, private storage containers, time-limited signed download links, `Content-Disposition: attachment` on downloads, DNS-resolved SSRF blocking in `assessments/judge0.py`. | Phase 1, 2, 5, 9 |
| **Remote Code Execution via Coding Tests** | Round 2 Assessments | Candidate code never runs inside Django or host OS shells; executed exclusively inside isolated, CPU/memory/time/network-restricted Judge0 containers. | Phase 7 |
| **PII & Financial Data Exposure** | Phone, candidate email, ID docs, bank account, CTC | Field-level authenticated encryption at rest (`Fernet` via `FIELD_ENCRYPTION_KEY`) + tenant-scoped HMAC-SHA256 lookup digest (`email_hmac`) on `Candidate`; raw emails redacted from `collected_data_json` and logs; `crm_report` SQL user strictly restricted to anonymized/aggregated reporting views. | Phase 1, 2, 9, 10 |
| **Unconsented Surveillance / Recording Abuse** | Aptitude Proctoring, AI Round 1 | Explicit pre-session consent checks ("I agree" / DPDP consent ledger) prior to recording; visible live recording indicator; capture stops immediately on consent withdrawal; every recording playback/download audited. | Phase 5, 6 |
| **DPDP Non-Compliance / Stale Media** | Recordings, Candidate profiles | Configurable recording retention (default 90 days) purged while retaining scores/reports; candidate self-service data export and deletion workflow. | Phase 10 |
| **Webhook Spoofing & Replay** | WhatsApp Cloud API, Marketplace | Fail-closed secret validation (no empty/default/placeholder `WHATSAPP_APP_SECRET`), cryptographic HMAC signature verification (`X-Hub-Signature-256`), and idempotency key deduplication before state mutation. | Phase 1, 4 |
| **Unsolicited Outbound WhatsApp** | `StaffWhatsAppSendView`, Chatbot, Interviews, Offers | `has_inbound_whatsapp_conversation()` (`apps/core/whatsapp_policy.py`) verifies prior tenant-scoped inbound WhatsApp session/verified webhook before any WhatsApp dispatch; unsolicited `StaffWhatsAppSendView` returns `403` + audit event, domain interview/offer helpers fall back to links-only email, and UI displays exact server `detail`. | Phase 6 |
| **Over-Privileged Cloud DB / Exposed `/jobs/*` & Judge0** | `infra/azure/{staging.bicep,docker-compose.prod.yml,nginx.prod.conf}`, `staging.py`, `.github/workflows/deploy-staging.yml` | Staging/prod fail closed unless `CRM_JOB_SECRET >= 32` non-placeholder chars (`staging.py`); Azure NSG exposes only `80/443` + CIDR-restricted `22`, PostgreSQL firewall allows only VM static IP with TLS `require_secure_transport=ON`, Nginx returns `403` publicly on `/jobs/*`, Judge0 binds solely to internal Docker network `judge0_net`, and CI/CD runs DDL strictly as `crm_migrate` while app containers use DML-only `crm_app`. | Phase 7 |
| **Secret Exposure in Git / Outboxes / Logs** | Repo, CI, Outboxes, Logs | `.gitignore` blocks `.env`, `.venv`, keys, sqlite/media files; `.env.example` holds placeholders only; recursive `redact_sensitive_payload` applied to `TEST_OUTBOX`, `MOCK_MAILBOX_FILE`, and logs; trusted-proxy `X-Forwarded-For` parsing. | Phase 0, 1, 2 |
| **Unauthorized Cron / Job Trigger or Replay** | `/jobs/{screening,reminders,no-show,offer-expiry,recording-cleanup}` | Fail-closed `HasValidJobSecret` requires non-placeholder `CRM_JOB_SECRET` >= 32 chars validated with constant-time `hmac.compare_digest` on `X-CRM-Job-Secret` (query-string secrets rejected); POST-only dispatch after auth (`403` unauthenticated, `405` non-POST); `JobExecutionLog` replay deduplication via `X-Idempotency-Key` + optional validated active `company_id` scoping; 24h cooldown on per-minute joining reminder sweeps. | Phase 4 |
| **BI Analytics PII Leak, SQL Lab Escape or RLS Spoofing** | Superset `/api/v1/{analytics,client/analytics}/superset/`, `v_report_*` views, `crm_report` role | Dedicated PostgreSQL `crm_report` account holds `SELECT` exclusively on 10 anonymized `v_report_*` views (zero emails/phones/CTCs/ID docs/recordings) and fails closed (`42501`) on all base tables; Superset strips SQL Lab & file uploads from `AnalystReadOnly`/`CRM_Guest_ReadOnly`; CRM guest-token builder enforces server-derived `company_id` + `recruiter_id`/`client_id` RLS clauses, ignores client-supplied tenant/RLS query overrides, blocks SSRF metadata IPs, and rejects Candidate accounts `403`. | Phase 5 |

---

## 3. Baseline Security Headers & Transport Controls (Configured in Phase 0+)

- `SECURE_CONTENT_TYPE_NOSNIFF = True`
- `X_FRAME_OPTIONS = "DENY"`
- `REFERRER_POLICY = "strict-origin-when-cross-origin"`
- `CSRF` & strict `CORS_ALLOWED_ORIGINS` (no wildcard `*` in staging/production)
- `JWT` short access lifetime (`15 min` default) + refresh token rotation & blacklisting (`ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True`)
- `DRF` global & scoped throttling (`auth_login`, `auth_register`, `passkey_auth`, `setup_redeem`, `totp_verify`, webhooks)
- Production/staging enforce HTTPS (`SECURE_SSL_REDIRECT`, `HSTS`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`) — mandatory for WebAuthn Passkeys outside localhost.
