# Threat Model & Security Controls — Recruitment & Staffing CRM

**Last Updated:** 2026-12-02 (Phase 11)  
**Compliance Baseline:** India Digital Personal Data Protection (DPDP) Act, 2023 · OWASP ASVS Level 2 · Brief Sections 4A, 6.5, 9, 10
**Operations & Rollback Runbook:** [RUNBOOK-STAGING-ROLLBACK.md](file:///d:/Rv/IQ/CRM/docs/RUNBOOK-STAGING-ROLLBACK.md)

---

## 1. Security Boundaries & Trust Zones

1. **Public Internet Zone:** Career pages, job feeds, public application endpoints, WhatsApp Cloud API webhooks, Marketplace webhooks.
   - *Untrusted inputs:* CVs (PDF/DOCX/images), form fields, chatbot messages, webhook payloads.
2. **Candidate Portal Zone (`portal_scope = "candidate"`):** Email OTP authenticated sessions; restricted strictly to the candidate's own profile, applications, tests, interviews, offers, and onboarding uploads.
3. **Client Portal Zone (`portal_scope = "client"`):** Email OTP authenticated sessions; restricted strictly to the client's own jobs and explicitly recruiter-shared candidate records.
4. **Staff CRM Zone:** JWT authenticated sessions (`Admin`, `HR Manager`, `Recruiter`, `Interviewer`, `Management`, `Super Admin`), enforced via dynamic `role_permissions` and `company_id` tenant scoping.
5. **Async Worker & AI Zone:** Celery workers, Redis broker, Shared AI Gateway (`Azure OpenAI`), MySQL 8 database.
6. **Untrusted Code Execution Zone:** Isolated self-hosted Judge0 worker cluster with no network egress and zero access to Django secrets or MySQL.

---

## 2. Threat Model & Mitigations

| Threat / Risk | Affected Area | Required Control | Verification Phase |
|---|---|---|---|
| **Cross-Tenant Data Leak / IDOR** | All APIs, exports, Celery tasks, Blob URLs | Mandatory `company_id` scoping on every tenant model, queryset, Celery payload, search index, and blob key prefix; server-side resolution only (never trust browser `company_id`); dual-company automated isolation tests. | Phase 0 (Abstract model), Phase 1+ |
| **Privilege Escalation / Broken Access Control** | Staff / Client / Candidate endpoints | Dynamic DB lookup against `roles`, `permissions`, `role_permissions`, `user_roles`; strict portal scope checks separating OTP portals from staff endpoints; object-level checks (`assigned` for Interviewers, `shared` for Clients). | Phase 1+ |
| **OTP Brute Force / Replay / Leakage** | Candidate & Client login, Offer acceptance | 6-digit OTPs hashed at rest (HMAC-SHA256 / Argon2/PBKDF2), short TTL (5–10 min), max retry attempts, IP/email rate limiting, single-use invalidation, zero plaintext OTP logging. | Phase 1, Phase 9 |
| **Prompt Injection via Malicious CVs / Chat** | AI Screening, Chatbot, AI Interviews | Centralized `AI Gateway` sanitizes/delimits untrusted candidate text, strips control directives, validates strict JSON schemas, and never grants AI direct DB/action execution authority. | Phase 3, 4, 6 |
| **AI Algorithmic Bias / Discrimination** | AI Screening & Evaluation | Fairness filter strips `gender`, `religion`, `caste`, `age`, `photo`, and `marital_status` prior to model inference; every score persists `reason` + `evidence` + `model_version`; human HR makes all final decisions. | Phase 3, 8 |
| **Malicious File Upload / Stored XSS / SSRF** | CV upload, ID photo, Proctoring clips, Onboarding docs | Strict MIME + magic-byte inspection, file size caps, sanitized filenames, private Azure Blob containers, time-limited SAS/signed download links, virus/malware scan hook, `Content-Disposition: attachment` on downloads. | Phase 2, 5, 9 |
| **Remote Code Execution via Coding Tests** | Round 2 Assessments | Candidate code never runs inside Django or host OS shells; executed exclusively inside isolated, CPU/memory/time/network-restricted Judge0 containers. | Phase 7 |
| **PII & Financial Data Exposure** | Phone, email, ID docs, bank account, CTC | Field-level authenticated encryption at rest (`Fernet` / AES-GCM via `FIELD_ENCRYPTION_KEY`); `crm_report` MySQL user strictly restricted to anonymized/aggregated reporting views (no phone, email, ID docs, recordings, or individual salaries). | Phase 1, 2, 9, 10 |
| **Unconsented Surveillance / Recording Abuse** | Aptitude Proctoring, AI Round 1 | Explicit pre-session consent checks ("I agree" / DPDP consent ledger) prior to recording; visible live recording indicator; capture stops immediately on consent withdrawal; every recording playback/download audited. | Phase 5, 6 |
| **DPDP Non-Compliance / Stale Media** | Recordings, Candidate profiles | Configurable recording retention (default 90 days) purged via scheduled Celery beat job while retaining scores/reports; candidate self-service data export and deletion workflow. | Phase 10 |
| **Webhook Spoofing & Replay** | WhatsApp Cloud API, Marketplace | Cryptographic HMAC signature verification (`X-Hub-Signature-256`) and idempotency key deduplication before state mutation. | Phase 1, 4 |
| **Secret Exposure in Git / Logs** | Repo, CI, Logs | `.gitignore` blocks `.env`, `.venv`, keys, sqlite/media files; `.env.example` holds placeholders only; structured log redaction for tokens, OTPs, passwords, and PII. | Phase 0+ |

---

## 3. Baseline Security Headers & Transport Controls (Configured in Phase 0+)

- `SECURE_CONTENT_TYPE_NOSNIFF = True`
- `X_FRAME_OPTIONS = "DENY"`
- `REFERRER_POLICY = "strict-origin-when-cross-origin"`
- `CSRF` & strict `CORS_ALLOWED_ORIGINS` (no wildcard `*` in staging/production)
- `JWT` short access lifetime (`15 min` default) + refresh token rotation & blacklisting (enabled in Phase 1 auth flows)
- `DRF` global rate-limiting (`AnonRateThrottle`, `UserRateThrottle`) configured in `base.py` and tightened per sensitive endpoint (OTP/webhooks)
- Production/staging enforce HTTPS (`SECURE_SSL_REDIRECT`, `HSTS`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`).
