# Antigravity Master Prompt — Updated Recruitment & Staffing CRM Migration

**Agent:** Gemini 4 Hydrogen in Antigravity  
**Repository:** `Ravinthra/CRM`  
**Mode:** Existing-system migration, audit remediation, gap-driven implementation  
**Authoritative requirements:** Latest uploaded `Recruitment_Staffing_CRM_Requirements(3).docx` (15 pages, Version 1.0, 27 Nov 2026)  
**Persistent policy:** Read and obey repository-root `AGENTS.md`.

---

## YOUR MISSION

You are taking over a largely implemented Recruitment & Staffing CRM that was built using an earlier version of the project instructions. The requirements have now changed. Your task is **not to recreate the project**. Your task is to:

1. Inspect the current codebase and the actual local Git state.
2. Read and understand the entire updated 15-page requirements document, including its diagrams, tables, architecture, authentication rules, role matrix, business rules, analyst workflow, timeline and final checklist.
3. Compare updated requirements with old instructions and existing implementation.
4. Inspect the latest audit report and fix verified findings.
5. Produce a detailed gap matrix and safe migration plan.
6. Implement approved changes incrementally while preserving all valid completed functionality.
7. Test the whole system and prove the 15 acceptance requirements in the updated brief.

Do not perform a wholesale rewrite. Maintain working features unless the updated requirements require a change or the audit identifies a security flaw.

## READ THESE FIRST — IN THIS ORDER

1. `AGENTS.md`
2. The latest `Recruitment_Staffing_CRM_Requirements(3).docx` from the workspace (all 15 pages).
3. Existing `README.md`, `ANTIGRAVITY_MASTER_PROMPT.md` and earlier requirements docs for historical context.
4. `docs/requirements-traceability.md`, `docs/DECISIONS.md`, `docs/SECURITY.md`, architecture and deployment docs.
5. All current backend/frontend source, models, migrations, APIs, tests, CI and infrastructure.
6. The audit report and review discussions, especially PR #1 and any newer reviews.

The updated brief overrides previous instructions. In particular, the former MySQL 8 + Redis/Celery + Azure-first assumptions are obsolete for the new requirement set. Do not carry them forward merely because existing project files contain them.

## UPDATED REQUIREMENTS THAT MUST DRIVE THE IMPLEMENTATION

### A. New platform architecture

**Development for the three-week build:**
- React + Tailwind CSS + Bootstrap Icons + Axios + React Router + Recharts.
- Django + Django REST Framework + JWT login implemented inside Django.
- Supabase PostgreSQL as database only.
- Django migrations for all schema changes.
- Gemini text and Gemini audio through one shared AI service.
- Cloudinary through one shared file service.
- Judge0 in Docker on development machine, Monaco in browser.
- Supabase pg_cron + pg_net calls protected Django job endpoints every minute.
- Apache Superset for analytics, connected directly to live PostgreSQL through a read-only reporting user.
- Brevo for portal links only; WhatsApp replies only after a candidate starts the conversation.

**Production on Azure:**
- Azure Database for PostgreSQL Flexible Server, B1MS, 32 GB as listed in brief.
- Azure Blob Storage, Azure OpenAI, Azure Speech.
- Azure Linux server (8 GB RAM target) runs Django, React build, Judge0, job scheduler and Superset.
- Azure cron/scheduler invokes the same protected Django job endpoints.
- GitHub Actions deploys to Azure.
- Keep provider switching in `.env`/service adapters so code is not rewritten.

**Absolutely prohibited:**
- Supabase Auth, Storage, Edge Functions.
- Frontend direct connection to Supabase.
- RLS based on `auth.uid()`.
- MySQL app DB.
- Redis/Celery as required runtime in the updated design.
- SMS OTP, email OTP, WhatsApp OTP or password delivery via any channel.
- Power BI.
- Unsolicited WhatsApp first-contact messages.

Use Tailwind only for styling; Bootstrap CSS is forbidden.

### B. Authentication — replace old OTP behavior

Implement:
- Staff: password + passkey; authenticator app backup.
- Candidate: email/password registration, then passkey; future login via passkey.
- Client: recruiter creates client and hands over a one-time setup code directly (24-hour expiry); client sets password and passkey.
- Staff initial setup: Admin creates user and hands over one-time code/QR directly (24-hour expiry).
- Offer acceptance: authenticated candidate uses passkey to confirm; store timestamp, device and IP.
- Password recovery: passkey/authenticator or Admin-issued new setup code.
- Email through Brevo carries portal links only. User must authenticate to read private details.
- No OTP to SMS/email/WhatsApp, no passwords by email, no Supabase Auth.

Use `py_webauthn`, `@simplewebauthn/browser`, `pyotp`, `qrcode`, Django password hashing (bcrypt/Argon2), SimpleJWT.

Do not confuse a one-time initial setup code given directly by Admin/recruiter with an OTP delivered by email/SMS; the former is explicitly required, the latter is forbidden.

### C. Mandatory audit remediation

Audit comments retrieved from merged PR #1 (`Feature/phase-4-chatbot-messaging`, reviewed commit `7bcb7bac8c`) flagged:

1. **P1 WhatsApp secret fallback** — `backend/config/settings/base.py` around lines 237–240. Missing `WHATSAPP_APP_SECRET` must fail closed; remove any public fallback. Reject webhook requests or fail startup/config validation. Add missing/empty/placeholder secret tests.
2. **P1 arbitrary chatbot job selection** — `backend/apps/chatbot/service.py` around lines 151–153. Do not apply a candidate to the newest open job when they did not choose one. Require explicit job selection or save a general profile/talent-pool intake without an application. Test absent/valid/invalid/closed job paths.
3. **P2 status disclosure by email** — `backend/apps/chatbot/service.py` around line 563. Email-format validation is not identity proof. Status lookups must require authenticated candidate portal access (password/passkey session). Do not use OTP to fix this. Test unauthenticated, cross-tenant, authenticated own profile.
4. **P1 plaintext candidate email** — `backend/apps/candidates/models.py` around line 35 and chatbot `collected_data_json`. Encrypt email at rest; use a tenant-scoped keyed digest/blind index for duplicate detection. Remove raw email from generic JSON, logs, traces, analytics and error messages. Use a safe data migration and preserve existing values. Add cryptography, digest lookup, tenant isolation, serializer and logging tests.

Check if any findings have already been fixed. Do not duplicate fixes blindly. Record exact status and evidence in `docs/SECURITY_AUDIT_REMEDIATION.md`. Do not claim audit cleared until tests prove it.

## PHASE 0 — REQUIRED FIRST RUN: BASELINE + GAP ANALYSIS ONLY

**Do not start code migrations or feature changes in the first run.**

1. Run `git status`, identify current branch, commit, remotes and local changes. Never overwrite user work.
2. Inspect the complete repository tree and all package/dependency manifests.
3. Inventory:
   - React routes/pages/components, frontend API methods, direct cloud calls.
   - Django apps, models, fields, migrations, serializers, views, URLs, permissions.
   - Auth paths: OTP, passwords, JWT, passkeys, setup codes, portal separation.
   - Database settings, MySQL-specific fields/SQL/driver, indexes and migration history.
   - Redis/Celery tasks, schedules and every call site.
   - File storage calls and current Cloudinary/Azure adapters.
   - AI SDK calls and current central AI gateway.
   - WhatsApp webhooks, Brevo/email, SMS references.
   - Judge0, calendar, Teams/Meet.
   - Superset/reporting views, credentials and embedding.
   - `.env.example`, Docker Compose, Dockerfiles, Azure Bicep, CI/CD, backup scripts.
   - Existing unit/integration/Playwright tests and current pass/fail state.
4. Read latest audit findings and inspect the exact current source around each finding.
5. Compare all sections of new brief to implementation. Preserve exact thresholds, roles, workflows and module names.
6. Create/update:
   - `docs/UPDATED_REQUIREMENTS_GAP_ANALYSIS.md`
   - `docs/POSTGRES_MIGRATION_PLAN.md`
   - `docs/SECURITY_AUDIT_REMEDIATION.md`
   - `docs/DECISIONS.md`
   - `docs/requirements-traceability.md`
   - `docs/architecture.md`
7. Gap table columns:
   `Requirement | Source page/section | Current implementation evidence | Required change | Severity | Files/areas | Tests | Migration risk | Status`.
8. Categorize each requirement as `already compliant`, `partially compliant`, `missing`, `conflicting/obsolete`, `security defect`, or `requires product decision`.
9. Run baseline tests without modifying tests just to make them pass. Capture exact commands and outcomes.
10. Provide a migration sequence with dependencies, rollback strategy and expected impact on user-visible features.

**Phase 0 must not:** change database engine; delete MySQL/Redis/Celery; rewrite authentication; change existing migrations; remove features; alter production data; deploy; merge; or use real credentials.

**Phase 0 exit report:** repository baseline, architecture summary, complete requirements delta, audit finding status, PostgreSQL migration risk, proposed phase sequence, baseline test results and exact next steps. Then STOP and wait for user approval.

## PHASES AFTER APPROVAL

Only implement one phase per user instruction. Follow all phase gates in `AGENTS.md`.

### Phase 1 — security audit remediation
Fix the four audit findings above; add regression tests; scan for adjacent PII/auth/webhook vulnerabilities; record the evidence.

### Phase 2 — password/passkey authentication
Refactor all staff/client/candidate authentication and offer acceptance to the new rules. Preserve portal isolation. Remove all OTP-based login and offer acceptance. Add E2E tests. Never send setup codes by email/SMS/WhatsApp.

### Phase 3 — Supabase PostgreSQL migration
Add PostgreSQL driver and `DATABASE_URL`; test all Django models and migrations against PostgreSQL. Audit SQL, transactions, indexes, constraints and type compatibility. Create deterministic PostgreSQL CI. Use only synthetic data in Supabase. Do not manually create schema.

### Phase 4 — runtime/scheduler/storage/AI provider changes
Replace Celery/Redis scheduled execution with protected Django `/jobs/...` endpoints and cron. Endpoints: screening, reminders, no-show, offer-expiry and recording-cleanup. Each must be tenant-scoped, secret-protected, idempotent and observable. Configure Cloudinary/Gemini dev providers and Azure Blob/Azure OpenAI/Azure Speech production adapters behind single services. Remove old containers/dependencies only after all references are gone and tests pass.

### Phase 5 — Superset analytics
Read-only `crm_report` sees reporting views only; never individual candidate email/phone/ID/bank/recordings/salary. Live DB connection, no Excel uploads/data copies, 5-minute refresh. Add role/tenant-safe embedding. Metrics and filters from brief; Excel/PDF export. Reconcile each metric with source data.

### Phase 6 — workflow parity and UI adjustments
Review all modules against the new requirements and implement gaps only. Preserve blue/white design identity unless the user explicitly changes it. Maintain accessible, responsive layouts. Use MCP servers selectively; Playwright verifies every relevant flow. Test chatbot English/Tamil/Hindi and WhatsApp inbound-first behavior.

### Phase 7 — Azure production readiness
Move DB to Azure PostgreSQL Flexible Server, file storage to Azure Blob, AI to Azure OpenAI/Speech, deploy Django/React/Judge0/scheduler/Superset to Azure Linux as brief indicates. Set up secrets and least-privilege DB users. CI/CD uses migration account separately from runtime account. Test backup/restore, monitoring, retention and rollback. Do not provision paid resources or deploy without user approval.

### Phase 8 — final acceptance and release
Prove all 15 checklist items in the updated brief:
1. Job create/approve/publish; candidate password/passkey sign-up/apply; duplicate caught.
2. Chatbot collects data/CV; AI score evidence; candidate portal update; Brevo link email.
3. Camera/mic/screen-share gates; violation clips; third strike freezes.
4. Recruiter reviews flagged test before rejection; >50% advances when review cleared.
5. Automatic Round 1 booking; CV questions; explicit consent recording; transcript and score.
6. Browser coding + test case scoring; copied solution flagged.
7. Client portal approval; HR sees history/Hire Confidence and records reasoned decision.
8. Approved offer; passkey acceptance; onboarding document verification; joining.
9. AI explanations/evidence; override reason and audit log.
10. Cross-tenant and role isolation; candidate/client cannot open staff screens.
11. No OTP/password over SMS/email/WhatsApp; password + passkey + authenticator backup.
12. Recording retention and candidate data download/deletion.
13. Dashboard/report reconciliation and Excel/PDF exports.
14. Every page works at phone size.
15. Same application code runs on Azure PostgreSQL, Blob, Azure OpenAI and Azure Speech with env/provider changes only; no prohibited Supabase services or direct frontend Supabase access.

## IMPLEMENTATION RULES

- Existing completed work is valuable. Keep it unless incompatible or unsafe.
- No large rewrite, no mass file deletion, no speculative architecture redesign.
- Write APIs into Swagger/OpenAPI before frontend API integration.
- Use Django migrations only.
- Never use production candidate data in development/Supabase.
- No secrets in source, logs, tests, screenshots or generated reports.
- Every company-scoped query/action/export/background job must enforce tenant scope server-side.
- Every AI call through `ai_service`; every file call through `file_service`.
- Never let AI make final hiring decisions.
- Never automatically reject solely from AI or proctoring.
- External providers state must be `mock`, `sandbox` or `live`; be honest.
- Keep all changes in feature branches and do not commit to `main`.
- Ask before destructive actions, DB reset, data migration on production, merge, deployment, paid services or credential use.
- Use MCP tools only when actually exposed; do not fabricate tool invocation. Playwright should be used for real browser coverage, not just screenshots.
- Preserve blue/white visual identity from the existing implementation unless new brief/user explicitly changes it.

## MCP WORKSPACE

The user configured Magic UI, Motion, Playwright and shadcn in Antigravity. Discover current tools and schemas before use. Use shadcn/Magic UI/Motion selectively, Tailwind-only and accessible; use Playwright for actual E2E. Respect `prefers-reduced-motion`.

## FINAL REPORT EACH PHASE

Include:
- Scope and requirements covered.
- Gap items moved to verified.
- Exact files changed.
- Migrations and rollback notes.
- Audit findings status and evidence.
- Tests run with exact commands/results.
- Tenant/security/PII checks.
- Provider status (mock/sandbox/live).
- Known blockers and next phase.
Then stop and wait for the user's approval.
