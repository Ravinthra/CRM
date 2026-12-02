# AGENTS.md — Recruitment & Staffing CRM (Updated Requirements / Existing-System Migration)

> **Operating mode:** migration-first, evidence-led, phase-gated. The CRM has already been implemented against an earlier brief. Do not rebuild it from scratch. Inspect the actual repository, identify deltas against the updated authoritative brief, remediate audit findings, migrate safely, and preserve working capabilities.

## 1. Sources of truth and conflict resolution

Read these sources before changing code:
1. The latest user-supplied `Recruitment_Staffing_CRM_Requirements(3).docx` (15 pages, Version 1.0, 27 Nov 2026). Treat it as the current approved requirements.
2. Current repository code, migrations, tests, CI workflows, infrastructure, docs and Git history.
3. Previous `AGENTS.md`, `ANTIGRAVITY_MASTER_PROMPT.md`, and prior brief only to understand implementation history—not as authoritative wherever they conflict with the updated brief.
4. Latest audit report(s), including GitHub PR reviews and security/code review comments.

If the updated brief conflicts with old instructions, the updated brief wins. If the updated brief is silent, preserve existing behavior unless it is unsafe, broken, or inconsistent with a stated requirement. Record any unresolved ambiguity in `docs/DECISIONS.md`; do not invent requirements.

**Never assume the local workspace or remote is empty.** Current connected repository: `Ravinthra/CRM`, default branch `main`. At last inspection it contained a substantial React/Django implementation, 15 backend domain apps, tests, CI, Azure/MySQL infrastructure and previous phase documentation. Re-check the actual local checkout and remote branch before work. GitHub audit comments found on merged PR #1 are mandatory remediation inputs (see section 7).

## 2. Updated architecture — mandatory

The updated brief changes the target architecture. Implement the following exactly.

### Development (three-week build)
- Frontend: React, HTML, CSS, Tailwind CSS, Bootstrap Icons, Axios, React Router, Recharts.
- Styling: Tailwind only. No Bootstrap CSS.
- Backend: Python, Django, Django REST Framework, JWT login implemented in Django.
- Database: Supabase PostgreSQL, **database only**. Frontend must communicate exclusively with Django APIs.
- Schema management: Django migrations only. Do not manually create/change tables in Supabase Dashboard.
- AI text: Gemini in development, through one shared `ai_service`.
- Voice AI interview: Gemini audio in development.
- Files: Cloudinary in development, only through a shared `file_service`.
- Scheduler: protected Django job endpoints invoked each minute by Supabase `pg_cron` + `pg_net`.
- Coding execution: Monaco Editor + Judge0 running in Docker on the development machine.
- Dashboard: Apache Superset, free/open-source, connected to PostgreSQL using a read-only reporting account and displayed inside CRM.
- Email: Brevo free plan, links only (never OTPs or passwords).
- WhatsApp: Business Cloud API, only after the candidate messages first; no outbound unsolicited first contact.

### Production (Microsoft Azure)
- Same React and Django code.
- Azure Database for PostgreSQL Flexible Server, Burstable B1MS, 32 GB as stated in the brief; enable `pg_cron` where supported/approved.
- Gemini adapter switches to Azure OpenAI in one shared AI service.
- Gemini audio switches to Azure Speech (speech-to-text and text-to-speech).
- Cloudinary adapter switches to Azure Blob Storage.
- Protected Django job endpoints are invoked by Azure cron/scheduler.
- Host React build, Django, Judge0, scheduler and Superset on the Azure Linux server (8 GB RAM described by the brief).
- GitHub Actions deploys to Azure.
- Environment configuration/provider adapters must make the move a configuration change, not a rewrite.

### Explicitly prohibited
- Supabase Auth.
- Supabase Storage.
- Supabase Edge Functions.
- Frontend-to-Supabase direct access.
- RLS policies dependent on `auth.uid()`.
- MySQL as the application DB.
- Redis/Celery as a required runtime architecture for this updated project (do not retain old Celery/Redis dependencies merely because old files use them; remove only after call-site/dependency analysis and test proof).
- Any SMS OTP service, WhatsApp OTP template, email OTP code, or password sent by email/SMS/WhatsApp.
- Power BI; use Apache Superset.
- WhatsApp outbound first-contact messaging.
- Direct job portal APIs without authorized partner access; MVP uses feeds and application-email ingestion.

Do not silently delete old infrastructure. First map dependencies, callers, data, CI, backups, deployment and migration effects. Remove obsolete MySQL/Redis/Celery artifacts only in the migration phase after parity checks and a rollback plan.

## 3. Authentication and identity — exact updated requirements

Use Django-owned authentication. Required libraries:
- Backend passkeys: `py_webauthn`.
- Frontend passkeys: `@simplewebauthn/browser`.
- Backup authenticator: `pyotp`.
- QR codes: `qrcode` (Python).
- Password hashing: Django built-in password hashing with bcrypt or Argon2.
- Tokens after sign-in: `djangorestframework-simplejwt`.
- HTTPS is required for passkeys.

Rules:
- Staff: password + passkey (fingerprint/face/phone PIN); authenticator app code as backup.
- Candidate: career-page registration with email + password, then add passkey; subsequent logins via passkey.
- Client: recruiter creates client and gives a one-time setup code valid 24 hours; client sets password and adds passkey.
- First staff setup: Admin creates user; CRM produces one-time setup code/QR valid 24 hours, handed over directly.
- Offer acceptance: candidate clicks Accept and confirms with passkey; save time, device and IP.
- Test/AI interview starts only from an authenticated portal link; camera face check matches profile photo.
- Forgot password: passkey/authenticator backup or Admin issues a fresh setup code.
- Updates are in portal and notifications; key events can email a portal link via Brevo. Emails carry links only.
- **No OTP ever** by SMS, email or WhatsApp. Never send passwords through any channel. No Supabase Auth.

Audit all existing account, candidate, client and offer workflows. Remove OTP-based login/acceptance paths and replace them with password/passkey/setup-code flows without accidentally removing legitimate one-time setup codes. Setup codes are not email OTPs; deliver them directly to the user as specified. Any email link must lead to a portal that requires authentication.

## 4. Core product workflow and user roles

Preserve and verify the full workflow:
job request/create/approval/publish → candidate application & duplicate check → multilingual chatbot → CV parse/profile → evidence-based AI screening → aptitude/proctoring → Round 1 scheduling and AI voice/video interview → Round 2 coding/practical → agency client review → HR interview and Hire Confidence → approved offer → passkey acceptance → onboarding docs → joining → live dashboards.

Roles: Admin, HR Manager, Recruiter, Interviewer, Management (read-only), Client, Candidate, plus separate platform Super Admin. Keep client and candidate portals isolated from staff screens.

Permission matrix and scope remain as described in updated brief pages 5–6:
- RBAC from `roles`, `permissions`, `role_permissions`, `user_roles`.
- Actions include create/read/update/delete/approve/override/export.
- Scopes: all/team/own/assigned.
- Every API checks authentication, permission and tenant.
- Interviewers only see assigned candidates.
- Clients only see candidates explicitly shared with them.
- Candidate/client portals cannot access staff screens.
- Frontend button hiding is never a security control.

All tenant-owned entities must carry `company_id`, or have an explicitly documented and enforced ownership relationship. Validate ownership consistency across every relation, file, reporting view, job, API, export and scheduled task.

## 5. Exact business rules to preserve

### Resume screening
- 0–100 weighted score: skills 40%, experience 25%, projects 15%, qualification 10%, other requirements 10%; editable per job.
- 60%+: Shortlisted; 40–59%: Recruiter review; below 40%: Not qualified.
- Show matched/missing skills, experience gap and CV lines used.
- Flag copied CV text, impossible dates and overlapping jobs for recruiter review.
- Blind mode hides name, photo, gender, age and college until shortlisted.
- Override requires written reason and audit.
- Never use gender, religion, caste, age, photo or marital status as AI scoring inputs.

### Aptitude and proctoring
- Camera, microphone, screen share, ID photo match, rules acceptance and explicit recording consent required before test.
- Randomize easy/medium/hard questions and order; timer per test.
- Violations: no face, multiple faces, looking away >5 sec, other voices, tab/window switch, leaving fullscreen, screen share stopped, copy/paste, phone detected.
- Strike 1 warning; strike 2 final warning; strike 3 freeze and recruiter review. Admin may choose terminate instead.
- Each violation has timestamp/type and 10-second clip/screenshot.
- Integrity score 100 minus configured points.
- Eye movement alone never grounds rejection. Recruiter marks flagged attempt Valid/Malpractice with reason.
- Pass: above 50% and integrity review cleared.

### Interviews and coding
- Round 1: 8–12 questions, 20–30 minutes, CV/job-based with follow-ups.
- Score weights: technical 35%, problem-solving 25%, practical understanding 20%, communication 10%, confidence 10%; 60%+ passes.
- Round 2 role-based coding, debugging, real-time problem and small project; 60%+ passes.
- Log copy/paste/tab switches; compare code with other candidates for plagiarism flags.
- Recording only after candidate clicks “I agree”; persist transcript with recording.
- One reschedule; no-show gets reminder and one additional slot, then No-show.
- HR feedback and reason mandatory before Selected/Rejected/On hold.

### Offers and onboarding
- Offer: designation, CTC breakup, joining date, location, probation, terms; HR Manager approval before sending.
- Default validity 7 days (editable), reminder day 5, expired day 7.
- Candidate accepts/rejects in portal. Accept is confirmed by passkey; preserve acceptance time/device/IP.
- Documents: ID, address, education, experience/relieving, last payslips, bank details, photo.
- HR verifies/rejects each with reason; candidate re-uploads rejected docs.
- Joining reminders; Joined/Not joined; not joined suggests next candidate.

### Privacy and secure handling
- Record consent for data use, recording and proctoring (brief references India DPDP Act 2023).
- Delete interview/proctoring recordings after default 90 days (editable); retain scores/reports.
- Candidate data export and deletion-request workflow.
- Encrypt phone, email, ID docs, bank details and salary. Least-privilege viewing.
- No OTP/password by SMS/email/WhatsApp.
- AI fairness rules above.
- Audit every recording view, override and decision with actor/time.
- Development/staging data must be synthetic only; real candidate data only in Azure production.
- Salary is INR annual CTC. Indian mobile numbers normalized with `+91`.

## 6. Shared services and provider switching

All provider-specific calls stay behind adapters/services. Keep business modules provider-agnostic.

### `ai_service` (single shared interface)
Use functions equivalent to:
- `read_cv`
- `match`
- `make_questions`
- `score_answer`
- `speech_to_text`
- chatbot answer generation / Hire Confidence inputs as required.

Development provider: Gemini (text + audio).
Production provider: Azure OpenAI (text) + Azure Speech (speech).
Persist each AI evaluation's score, reason, evidence, model/provider version and timestamp; track AI usage per company. Validate structured output, guard against prompt injection, retry safely, log usage without leaking PII, and keep final hiring decisions human-controlled. No domain app may call an AI SDK directly.

### `file_service`
Single interface: `upload`, `get_url`, `delete`.
Development: Cloudinary. Production: Azure Blob. Private files, tenant checks, content validation, short-lived access URLs, retention cleanup. No direct Cloudinary/Blob calls from feature modules.

### Messaging
- Brevo: email links only, never OTP/password.
- WhatsApp Business Cloud API: only respond after the candidate messages first. Verify webhook signatures and idempotency.
- In-app notifications and portal status updates.
- No SMS service.

### Job endpoints and scheduler
Create/retain protected Django endpoints:
- `/jobs/screening`
- `/jobs/reminders`
- `/jobs/no-show`
- `/jobs/offer-expiry`
- `/jobs/recording-cleanup`

Protect each using a strong job secret, constant-time compare where applicable, strict method/permissions, replay/idempotency control, tenant scoping and safe logging. In development use Supabase `pg_cron` + `pg_net` to invoke each minute. Production uses Azure cron/scheduler to invoke same endpoints. Business logic remains in Django, not in SQL functions, Edge Functions or Supabase.

## 7. Audit report — mandatory remediation

The latest available audit evidence retrieved from merged GitHub PR #1 (`Feature/phase-4-chatbot-messaging`, review commit `7bcb7bac8c`) includes the following findings. Verify current code before editing; findings may have been partly fixed since review.

### P1 — fail closed when WhatsApp app secret is missing
- Location cited: `backend/config/settings/base.py` around lines 237–240.
- A committed fallback secret permits forged webhook signatures if `WHATSAPP_APP_SECRET` is absent.
- Required: no public/default/placeholder secret accepted at runtime. Startup/config validation must fail in live configuration, or webhook must reject all requests if secret is absent. Tests must prove missing, empty and placeholder secrets fail closed. Rotate any real secret if exposure is suspected. Never print secrets.

### P1 — require explicit job selection for chatbot applications
- Location cited: `backend/apps/chatbot/service.py` around lines 151–153.
- Global career chatbot currently appears to select newest open job when no job slug was provided.
- Required: never create application against an arbitrary job. Ask candidate to select a job, or store a general talent-pool/profile intake with no application until explicit job selection. Test no-job flow, valid selected job, invalid/closed job, and tenant/company scoping.

### P2 — verify identity before status lookup
- Location cited: `backend/apps/chatbot/service.py` around line 563.
- Chatbot marks `identity_verified` after format validation and consent without proof; status lookup by email alone exposes application status.
- Required: no identity flag until authenticated account/passkey session or another approved secure proof. Under the new brief, do not add email/SMS OTP. Prefer login-required candidate portal status access. Public chatbot cannot reveal application status based on email/phone knowledge. Test unauthenticated attempts, cross-tenant lookup, and authenticated own-record access.

### P1 — encrypt candidate email at rest
- Location cited: `backend/apps/candidates/models.py` around line 35; chatbot `collected_data_json` also stores email plaintext.
- Required: encrypt email at rest; use a tenant-scoped keyed lookup digest/blind index for exact matching and duplicate detection. Never place raw email in generic JSON payloads, logs, traces, analytics or error reports. Search all copies/exports/backups and migration paths. Existing data handling must be migrated carefully with a data migration, not by dropping values. Keep email display/decryption behind role/permission checks. Add round-trip, lookup, uniqueness, tenant isolation, serialization-redaction and log-redaction tests.

### Review management
- The PR review summary states unresolved findings existed on reviewed commit. Re-fetch current review state if available. Do not claim findings resolved unless code + regression tests prove it.
- Add each finding to `docs/SECURITY_AUDIT_REMEDIATION.md` with severity, file/area, status, fix commit/PR and tests.

## 8. Existing code migration — preserve, don't rewrite

The current repo is a substantial implemented CRM with existing frontend pages, Django apps, migrations, tests, CI and infrastructure. First inventory exact state. Known previous artifacts include:
- `backend/apps/` domains: accounts, ai_gateway, analytics, aptitude, assessments, candidates, chatbot, core, hiring, interviews, jobs, offers, privacy, rbac, tenants.
- `frontend/src/pages/` includes staff overview, jobs, applications, candidates, screening board, aptitude, interview calendar/detail, Round 2 library/report, client portal, HR interviews, offers, onboarding, analytics, privacy, audit logs, settings, role/user management and candidate/client portal pages.
- Existing test files include phase tests and Playwright E2E.
- Old DB/infrastructure files include `docker-compose.yml`, `infra/mysql/*`, MySQL settings and Azure Bicep using MySQL/Redis.

This inventory is a starting clue, not proof. Inspect current checkout.

Migration principles:
1. Preserve all working modules, page routes, API behavior and useful test fixtures.
2. Avoid a full rewrite or deleting existing apps.
3. Build requirement-to-code traceability: new requirement → current implementation → delta → files/models/API/tasks/tests → status.
4. Do not alter DB engine until you have a complete dependency inventory and migration plan.
5. Build PostgreSQL parity tests and run full tests on PostgreSQL before decommissioning MySQL.
6. Django migrations remain the only schema source. Do not hand-edit Supabase schema.
7. Audit UUID/JSON/index/constraint/transaction/locking/raw SQL/backend-specific expressions for PostgreSQL compatibility.
8. Verify encrypted PII migrations and data compatibility; never copy real candidate PII into Supabase development.
9. Keep a reproducible synthetic demo dataset; test two companies with disjoint data.
10. If no production data exists, document that fact only after checking; never infer it.
11. Keep a rollback route to the last known working branch. Use feature branches and PRs; never commit to main.
12. No force push, branch deletion, production migration, data drop or deploy without explicit approval.

## 9. Superset analytics architecture

- Use Apache Superset (free/open-source); do not use Power BI.
- Superset reads directly from the live CRM PostgreSQL database using `crm_report` read-only access to reporting views only.
- Reporting DB account must not see personal phone/email, identity documents, recordings or individual salary.
- Do not provide write permissions or SQL Lab/code workflow to the analyst team.
- Analysts build charts/dashboard visually and do not write code.
- Dashboards refresh every 5 minutes.
- Embed/show dashboards in CRM with the same user session and enforce company/role filter; never trust a client-controlled tenant filter.
- Required metrics: open jobs; applications today/week; pipeline funnel; shortlist rate; aptitude pass rate; average score per round; interviews today; offers sent/accepted/declined; joinings; time-to-hire; cost-per-hire; top sources/source quality; recruiter performance; pending integrity reviews.
- Reports filters: date range, job, recruiter, client, source. Excel and PDF export.
- Verify each number against database facts; each role sees only permitted scope.
- Create safe PostgreSQL reporting views and test leakage with two companies. Avoid materialized copies unless explicitly justified; brief says live data, no data copy/import.
- Superset secrets and admin account never committed. Analysts use read-only accounts.

## 10. Technology and configuration transition checklist

Inspect and update at minimum:
- Django DB settings from MySQL/PyMySQL to PostgreSQL driver and Supabase `DATABASE_URL` for development; Azure PostgreSQL URL for production.
- `backend/requirements.txt` and lock/dependency files; use a PostgreSQL driver compatible with deployed runtime.
- `docker-compose.yml`: remove MySQL/Redis/Celery runtime and provide local app + Judge0 + Superset infrastructure as appropriate; Supabase itself is remote cloud DB, not self-hosted replacement.
- `.env.example`: `DATABASE_URL`, Gemini keys/config, `FILE_STORAGE=cloudinary|azure_blob`, Cloudinary config, Brevo key, WhatsApp token/app secret, Judge0 URL, job secret, Superset config, Azure configuration placeholders. Never include real keys.
- `infra/mysql/*`: archive/remove only after replacement docs/scripts and test confirmation; add PostgreSQL-specific DB role grants / reporting views / backup-restore scripts.
- `infra/azure/*`: replace MySQL/Redis resources with Azure Database for PostgreSQL Flexible Server, Azure Linux host requirements, Azure Blob, Azure OpenAI, Azure Speech, Judge0, cron scheduler and Superset. Reconcile resource sizing/cost and network/security.
- `.github/workflows/*`: migration deployment uses `crm_migrate`; runtime `crm_app` must not have CREATE/ALTER/DROP/GRANT. Deploy migrations safely before app rollout and support rollback.
- README, runbooks, architecture, security, traceability, env docs.
- remove Celery/Redis code only after confirming no active tasks depend on them; port scheduled behavior to idempotent `/jobs/...` endpoints and scheduler invocation.
- Add PostgreSQL-specific CI test service and run all backend tests against it.
- Supabase project setup is manual; never ask Gemini to invent project URL/keys. Use `.env` locally and explain user actions.

## 11. Git, branch and safety rules

- Inspect `git status`, branches, remotes and latest commit before edits.
- Use a feature branch such as `migration/updated-requirements-postgres` or small task branches.
- Never commit to `main`; never force push.
- Keep changes small and independently reviewable.
- Run tests before commits and after merges.
- Do not automatically merge PRs or deploy.
- Never hardcode credentials or secrets.
- External integrations must be labelled `mock`, `sandbox` or `live`; do not claim live without real credentials and integration evidence.
- Avoid adding paid services without explicit approval. The brief identifies Superset and login components as free/open-source; cloud hosting/provider services may consume Microsoft credits or incur costs. Warn before provisioning.

## 12. MCP tools

User enabled local Antigravity MCP servers: Magic UI, Motion, Playwright and shadcn. Discover actual tools at session start. Use Playwright for real browser tests. Use Motion/Magic UI/shadcn selectively and keep Tailwind-only styling. Do not claim MCP use unless actually invoked. Respect reduced motion.

## 13. Required docs and artifacts

Maintain:
- `docs/requirements-traceability.md`
- `docs/architecture.md`
- `docs/roadmap.md`
- `docs/DECISIONS.md`
- `docs/SECURITY.md`
- `docs/SECURITY_AUDIT_REMEDIATION.md`
- `docs/POSTGRES_MIGRATION_PLAN.md`
- `docs/PROVIDER_SWITCHING.md`
- `docs/SUPERSET_ANALYTICS.md`
- `docs/DEPLOYMENT-AZURE.md`
- Updated README and `.env.example`.

Each requirement entry should contain source page/section, implementation, test and state: `not started`, `in progress`, `verified`, `blocked`, or `not applicable`.

## 14. Phase-gated migration and delivery plan

### Phase 0 — Baseline audit and delta analysis (START HERE; no destructive edits)
- Record commit SHA, branch, clean/dirty status and remotes.
- Inventory frontend/backend apps, routes, models, migrations, APIs, external SDK calls, settings, env variables, jobs/schedulers, DB-specific SQL, CI, deployment, tests and docs.
- Read the full new 15-page brief and compare with old brief and current code.
- Review audit findings in section 7 and verify whether each remains open.
- Produce `docs/UPDATED_REQUIREMENTS_GAP_ANALYSIS.md` with columns: requirement/source, existing implementation, mismatch, severity, recommended change, affected files, regression tests, migration risk.
- Produce `docs/POSTGRES_MIGRATION_PLAN.md` including migration path, compatibility risks, CI and rollback.
- Produce security remediation ledger and architecture decision records.
- Run baseline tests and capture exact outcomes; don't modify tests to hide failures.
- **Do not change DB engine, remove dependencies, alter migrations, change authentication, or delete infrastructure in Phase 0.**
- Gate: report baseline and migration design; wait for approval.

### Phase 1 — P0/P1 security audit remediation
- Fix WhatsApp secret fail-closed behavior.
- Fix explicit chatbot job selection.
- Fix status lookup requiring authenticated candidate portal identity.
- Encrypt email at rest with tenant-scoped blind index/digest; clean PII copies in chatbot JSON/logs.
- Add tests, docs and audit ledger.
- Review all public endpoints, tenant boundaries and webhook validation.
- Gate: all security regressions pass; no P1/P2 finding remains open from the retrieved review without documented exception.

### Phase 2 — Authentication migration to password + passkey
- Implement staff/candidate/client setup flows as stated.
- Add passkey registration/authentication, pyotp backup, setup QR/code valid 24h.
- Remove email/SMS/WhatsApp OTP and OTP offer acceptance; replace offer confirmation with passkey.
- Ensure Brevo email link only; no portal sensitive data in messages.
- Add isolated portal auth and E2E security tests.
- Gate: test all role and portal authentication journeys.

### Phase 3 — PostgreSQL/Supabase development migration
- Add PostgreSQL driver/config with DATABASE_URL.
- Validate all Django models/migrations and raw SQL on PostgreSQL.
- Set Supabase DB pool/connection behavior safely; connection secrets only in env.
- Create local/CI PostgreSQL service for deterministic tests; dev target points to Supabase.
- Run migrations and full backend suite against PostgreSQL.
- Validate permissions and tenant isolation; Supabase receives only fictional development data.
- Gate: PostgreSQL tests and schema parity verified; rollback documented. Do not point production data at Supabase.

### Phase 4 — Replace legacy runtime and infrastructure
- Port Celery tasks to protected Django job endpoints and cron invocation.
- Build scheduler setup and idempotent handling.
- Remove Redis/Celery/MySQL containers/dependencies/scripts only after no call sites remain and CI passes.
- Configure Cloudinary file adapter for dev; preserve Azure Blob adapter for prod.
- Configure Gemini text/audio adapters behind ai_service.
- Gate: scheduled tasks, storage and AI adapters pass contract tests.

### Phase 5 — Superset analytics and reporting
- Add PostgreSQL reporting views, strictly read-only `crm_report`.
- Setup Superset in Docker for local analyst use and Azure production deployment.
- Embed safely with tenant/role security; 5-minute refresh.
- Verify charts, filters, Excel/PDF exports and exact reconciliation.
- Gate: two-tenant and multi-role analytics tests pass.

### Phase 6 — Updated integrations and business rule parity
- Verify all workflow modules against updated brief.
- Ensure Brevo link-only messaging; WhatsApp inbound-first only.
- Verify Gemini audio development / Azure Speech production, Cloudinary / Azure Blob, Judge0 Docker.
- Implement any missing business rules and UI changes identified in delta matrix.
- Gate: end-to-end hiring journey works using fictional users/data.

### Phase 7 — Azure production architecture and deployment readiness
- Azure PostgreSQL Flexible Server B1MS/32 GB as stated (validate actual availability/quotas with Azure; do not silently substitute).
- Azure Linux server 8 GB RAM target; Django, React build, Judge0, scheduler and Superset.
- Azure Blob, Azure OpenAI, Azure Speech.
- GitHub Actions deployment and safe migration role.
- Secrets only in secure environment/Key Vault; backup/restore and monitoring.
- Gate: staging deployment and all acceptance criteria pass. Actual production deploy requires explicit user approval.

### Phase 8 — Full acceptance and release hardening
- All section 10 acceptance items from updated brief.
- Desktop/tablet/mobile; browser compatibility; accessibility; performance; security; recovery.
- CI green; no open critical/high severity issue; audit ledger current.
- Present release report; wait for explicit approval to merge/deploy.

## 15. Per-phase report template

After every phase report:
1. Phase and scope.
2. Requirements addressed (page/section).
3. Code changed with paths.
4. Audit items fixed and evidence.
5. Tests run with exact command/result.
6. Migrations/DB status and rollback.
7. Integrations status (`mock` / `sandbox` / `live`).
8. Security/tenant/PII implications.
9. Known blockers and remaining findings.
10. Next phase recommendation.

**Stop after each phase and wait for the user's explicit approval.** Never claim completion based on implementation alone.
