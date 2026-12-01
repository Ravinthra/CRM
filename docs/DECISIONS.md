# Architecture Decisions & Open Questions (`DECISIONS.md`)

**Last Updated:** 2026-11-30 (Phase 5)

---

## Architecture Decision Records (ADRs)

### ADR-001: Monorepo Layout & Python Toolchain (`uv` Python 3.12)
- **Context:** The repository starts greenfield (`feature/phase-0-scaffold`) with `AGENTS.md` and `ANTIGRAVITY_MASTER_PROMPT.md`. The Windows host has Python 3.15.0/3.15.2 globally and `uv 0.10.8`. Many enterprise Python packages in the mandated stack (MySQL drivers, Celery/kombu, WeasyPrint/Pango/CFFI, cryptography, numpy) target stable LTS Python releases and lack prebuilt Windows wheels on bleeding-edge Python 3.15.
- **Decision:** Organize the repository as a clean monorepo (`backend/`, `frontend/`, `docs/`, `infra/`, `.github/`) and provision `backend/.venv` using **Python 3.12 (`3.12.13` via `uv`)** alongside **Django 5.2 LTS** + DRF.
- **Rationale:** Python 3.12 + Django 5.2 LTS guarantees mature binary wheels on Windows and Linux Azure App Service/containers, predictable Celery 5 compatibility, and security support through 2028.
- **Consequences:** All backend commands run cleanly inside `backend/.venv` without mutating host Python.

### ADR-002: MySQL 8 Primary Configuration & Local Offline Fallback Policy
- **Context:** The brief mandates **MySQL 8** and **Celery + Redis**. Inspection of the current Windows workstation showed Docker Desktop, `mysql`/`mysqld`, `redis-server`, and WSL are not currently installed locally.
- **Decision:**
  1. `config/settings/base.py`, `config/settings/local.py`, `config/settings/staging.py`, `.env.example`, and `docker-compose.yml` strictly configure **MySQL 8** (`django.db.backends.mysql` with `PyMySQL` MySQLdb shim for cross-platform Windows/Linux installs, `utf8mb4`, `STRICT_TRANS_TABLES`) and **Redis/Celery**.
  2. `infra/mysql/init-users.sql.example` documents the exact 5 MySQL database users specified in Brief Section 4A (`crm_app`, `crm_migrate`, `crm_report`, `crm_backup`, `crm_admin`).
  3. An explicit opt-in `config/settings/test.py` (or `ALLOW_SQLITE_FALLBACK_FOR_TESTS=true` strictly in local dev/unit tests) is provided ONLY so Phase 0 offline unit checks and boot checks can run when a MySQL daemon is absent locally. Staging and production fail closed if MySQL 8 is missing.
  4. `/api/v1/health/ready/` explicitly reports the active database backend (`mysql` vs `sqlite3-fallback`) and Redis broker reachability (`ok` vs `unavailable`) — never disguising a fallback as live MySQL/Redis.
- **Consequences:** Phase 0 smoke/unit verification succeeds transparently while accurately flagging local MySQL 8 / Redis installation as a prerequisite before Phase 1 multi-tenant integration tests run against real MySQL 8.

### ADR-003: API-First Documentation via `drf-spectacular` (OpenAPI 3 + Swagger UI)
- **Context:** Brief Section 3 and `AGENTS.md` Section 13 require API definitions to be added to Swagger/OpenAPI before frontend implementation.
- **Decision:** Use `drf-spectacular` serving OpenAPI 3.0 schema at `/api/schema/`, Swagger UI at `/api/docs/`, and ReDoc at `/api/redoc/`, configured with Bearer JWT security definitions in Phase 0.
- **Rationale:** Actively maintained, schema-accurate for DRF, supports custom auth schemes and CI schema checks (`manage.py spectacular --validate`).

### ADR-004: Frontend Stack — Vite + React + TypeScript + Tailwind CSS v3 + shadcn/ui + Magic UI + Motion
- **Context:** Brief mandates React, HTML, CSS, Tailwind CSS (no Bootstrap CSS; Bootstrap Icons allowed), Axios, React Router, Recharts. User enabled MCP servers: Magic UI, Motion, Playwright, shadcn.
- **Decision:** Scaffold `frontend/` using **Vite + React 19 + TypeScript + Tailwind CSS v3.4**, `bootstrap-icons`, `axios`, `react-router-dom`, `recharts`, `motion` (`motion/react`), `clsx`, `tailwind-merge`, `class-variance-authority`, and `lucide-react` (for shadcn internal icon slots where needed alongside `bootstrap-icons`).
- **Rationale:** Tailwind v3.4 integrates predictably with shadcn/ui (`components.json`), Magic UI registry components (`blur-fade`, etc.), and CSS custom properties defined in `src/styles/tokens.css` for the mandatory Blue-and-White theme (`#2563EB`, `#F8FAFC`, `#FFFFFF`).
- **Consequences:** Every portal imports the shared `tokens.css` and wraps UI motion in `<MotionConfig reducedMotion="user">`.

### ADR-005: Integration Adapter Registry & Honest Readiness Labels
- **Context:** External credentials (Azure OpenAI, Document Intelligence, Speech, Blob Storage, Judge0, WhatsApp, MSG91, Microsoft Graph, Google Calendar) are not yet provisioned in Phase 0.
- **Decision:** Implement `apps/core/adapters.py` exposing an integration status registry with explicit `mock | sandbox | live` states derived solely from validated runtime configuration/health.
- **Rationale:** Prevents accidental false claims of live integrations and makes missing credentials immediately visible in `/api/v1/health/ready/` and the System Readiness UI.

### ADR-006: Synthetic Seed Data Strategy (Zero Real PII)
- **Context:** Brief Section 9 and `AGENTS.md` Section 10 strictly prohibit real candidate data, real CVs, or real recordings in development or tests.
- **Decision:** Provide `manage.py seed_synthetic_data --check-only` in Phase 0 (with a deterministic synthetic generator using clearly fictional `@example.test` / `@synth-crm.invalid` domains and `+9190000xxxxx` reserved dummy numbers starting in Phase 1+). All generated files are verified against PII hygiene rules in CI.

### ADR-007: Isolated Docker MySQL 8 Container Port Override (`MYSQL_HOST_PORT`)
- **Context:** During Phase 1 setup, port `3306` on the host workstation was found occupied by an existing `MySQL80` Windows service (`mysqld.exe`).
- **Decision:** Parameterized the host port binding in `docker-compose.yml` via `${MYSQL_HOST_PORT:-3306}:3306`, keeping `3306` as the default in `.env.example` and CI while setting `MYSQL_HOST_PORT=3307` / `DB_PORT=3307` in the local gitignored `.env` for the isolated `crm-mysql-1` container (`MySQL 8.0.46`).
- **Consequences:** All Phase 1 migrations, runtime `crm_app` DML verification, and integration/E2E tests run against a real isolated MySQL 8.0.46 instance without touching host system databases.

### ADR-008: Phase 2 Tenant-Scoped `+91` Phone HMAC Deduplication, Private CV Storage, and Source Cost Ledger
- **Context:** Brief Section 3 & 5 require normalizing Indian mobile numbers to `+91`, encrypting phone numbers at rest, AND detecting/linking duplicate candidates by email and mobile across applications inside each company without cross-tenant leakage. Brief Section 9 requires storing CVs privately and issuing short-lived authorized download links. `Q-002` noted tracking source/recruitment costs per job/source.
- **Decision:**
  1. `Candidate` stores Fernet-encrypted `+91` phone in `phone_encrypted`, masked tail in `phone_last4`, and a tenant-scoped HMAC (`HMAC-SHA256(SECRET_KEY, f"{company_id}:{normalized_phone}")`) in indexed `phone_hmac` via `compute_phone_hmac`.
  2. `backend/apps/core/storage.py` validates CV uploads (`.pdf` `%PDF-`, `.docx` ZIP header & structure, `.doc` OLE2 magic bytes, max 10 MB), stores objects outside web roots under `local_storage/<company_id>/cvs/...` (explicit `mock` adapter for Azure Blob Storage), and authorizes private downloads through short-lived `TimestampSigner` links plus audit events (`cv.downloaded`).
  3. `JobSource` (`db_table="sources"`) includes `cost_amount_inr` (INR) so Phase 10 cost-per-hire analytics can reconcile source costs accurately.
- **Consequences:** Duplicate `+91` detection is $O(1)$ indexed without decrypting table rows, cross-tenant phones produce distinct HMACs, and zero raw CVs are exposed publicly.

### ADR-009: Phase 3 CV Parsers, Single Shared AI Gateway Persistence, and Blind Mode Evidence Redaction
- **Context:** Brief Section 3 mandates `pdfplumber`, `python-docx`, and Azure Document Intelligence for scanned CVs, with all AI inference/embeddings going through one shared AI service and Blind Mode hiding name, photo, gender, age, and college until shortlisted.
- **Decision:**
  1. Pinned `pdfplumber>=0.11.11,<1.0` and `python-docx>=1.2.0,<2.0` in `backend/requirements.txt`. Unreadable/minimal PDFs route gracefully to `AzureDocIntelAdapter` (`mock` mode unless live credentials are present).
  2. Created dedicated Django app `apps.ai_gateway` (`AIEvaluation` model, `db_table="ai_evaluations"`) backing `apps.core.ai_gateway` so every screening match and embedding call logs tokens, model version, adapter mode (`mock`/`live`), INR cost estimate, reason, and cited evidence per `company_id`.
  3. AI fairness scrubbing strips protected attributes, candidate name words, college lines, and prompt-injection directives before scoring/embeddings; `ScreeningResultSerializer` and `ApplicationSerializer` additionally redact identity fields and CV evidence lines server-side whenever Blind Mode is active (`final_outcome != "shortlisted"`).
  4. Explicit screening endpoints (`/applications/{id}/screen/`, `/jobs/{id}/screen-all/`) and Celery tasks (`candidates.screen_application`, `candidates.screen_job_batch`) keep Phase 2 intake synchronous contracts decoupled until triggered.
- **Consequences:** Identical CVs differing only in demographic attributes or candidate names produce byte-exact identical numeric scores (`40/25/15/10/10`), prompt injections cannot inflate scores, and Blind Mode cannot leak PII via API evidence snippets.

### ADR-010: Phase 4 Multi-Language Chatbot Intake, Privacy-Scoped Status Lookup, and Signed Idempotent WhatsApp Webhook
- **Context:** Brief Section 5 Step 3 & Section 7.1 mandate a Website and WhatsApp chatbot supporting English, Tamil, and Hindi that collects all 9 profile fields plus CV, supports status checks, interview slot booking preference, and live recruiter handoff while enforcing DPDP consent, tenant isolation, and replay-safe WhatsApp webhooks.
- **Decision:**
  1. Implemented `apps.chatbot` (`chatbot_sessions`, `chatbot_messages`, `whatsapp_webhook_events`) with a promise-synchronized floating `<ChatbotWidget />` on Career Pages & Candidate Portal plus a staff `/app/chatbot` console (`ChatbotInboxPage.tsx`).
  2. Public status lookup (`status_check`) never discloses application details unless the candidate session is authenticated via a tenant-scoped Candidate Portal JWT or verified via matched `email` + encrypted/HMAC `+91` phone within that `company_id`.
  3. Intake collection validates explicit DPDP Act 2023 consent (`consent_accepted=true`), persists all 9 collected items onto `Candidate` (adding `Candidate.availability`), `CandidateSkill`, `ConsentRecord`, and `Application`, and automatically invokes M3 `run_application_screening` and notification dispatch.
  4. Inbound WhatsApp Cloud API webhook verifies `hub.verify_token` on `GET`, validates `X-Hub-Signature-256` with `hmac.compare_digest` (`403` on tamper), and enforces `(company_id, external_message_id)` uniqueness in `WhatsAppWebhookEvent` so webhook retries return cached responses with `duplicate_replayed: true` and zero side effects.
  5. Open-ended FAQ questions route strictly through `AIServiceGateway.answer_chatbot_question` (`module="chatbot"` in `ai_evaluations`) with prompt-injection scrubbing.
- **Consequences:** End-to-end EN/TA/HI intake succeeds across Web and WhatsApp channels while preventing PII enumeration, unconsented profile writes, unsigned webhook injection, or duplicate webhook processing.

### ADR-011: Phase 5 Proctored Aptitude Gate, 3-Strike Integrity Review, and Private Evidence Storage
- **Context:** Brief Section 6.2 & Section 10 mandate pre-test camera, microphone, full-screen share, ID photo match, rules acceptance, and DPDP consent gates; randomized difficulty-weighted question papers; >50% strict pass threshold; 9 tracked violation types with 10s clip/screenshot evidence; 3-strike freeze/terminate configuration; protection against eye-movement-only auto-rejection; and mandatory reasoned human review.
- **Decision:**
  1. Implemented `apps.aptitude` (`question_bank`, `aptitude_tests`, `test_attempts`, `aptitude_answers`, `proctoring_violations`) with server-frozen per-candidate randomized question papers (`correct_option_index` stripped from all candidate serializers).
  2. `CandidateAttemptStartView` strictly enforces all 6 device/consent gates + invite expiry before issuing questions and persists `ConsentRecord` entries for `proctoring` and `recording`.
  3. Proctoring evidence PNG/JPG/WEBM/MP4 assets validate magic bytes in `apps.aptitude.storage`, store privately under `local_storage/<company_id>/proctoring/<attempt_id>/...`, and serve strictly via RBAC + short-lived `TimestampSigner` links logging `AuditLog(action="proctoring.evidence_viewed")`.
  4. Strike 3 reads `CompanySettings.proctoring_strike_action` (`freeze` vs `terminate`) while always transitioning flagged attempts to `ApplicationStatus.UNDER_INTEGRITY_REVIEW` without auto-rejecting candidates solely for eye gaze (`looking_away`) or unreviewed flags until a recruiter records `Valid` or `Malpractice` with a mandatory written reason.
  5. Browser proctoring (`CandidateAptitudePage.tsx`) uses native WebRTC `getUserMedia` / `getDisplayMedia`, fullscreen tracking, clipboard prevention, visibility listeners, and `<canvas>` PNG evidence capture (with fake-media stream harness in Playwright E2E) without blocking offline environments on unbundled WASM CDNs.
- **Consequences:** Candidate assessments remain tamper-resistant, auditable, fair (zero automated eye-gaze rejections), and fully isolated per `company_id`.

### ADR-012: Phase 6 Round 1 AI Interviews, Availability Locking, Explicit Recording Consent & Weighted Scorecard
- **Context:** Brief Section 5 Steps 9–10, Section 6.3, and Section 10 Test 5 require interviewer availability, candidate slot booking, Outlook/Google calendar adapters, reschedule-once limits, no-show reminder + 1 retry slot -> `No-show`, explicit `"I agree"` DPDP recording consent before entering/recording, 8–12 tailored CV+job questions over 20–30 minutes with adaptive weak-answer follow-ups, transcript + private recording storage, `35/25/20/10/10` weighted scoring (`>= 60%` pass), and `Interviewer` (`assigned` only) / `Management` (`recordings.read` denied) RBAC isolation.
- **Decision:**
  1. Implemented `apps.interviews` (`interviewer_availability`, `interviews`, `interview_recordings`, `interview_transcripts`, `interview_scorecards`) and extracted shared private binary storage helpers (`store_tenant_private_bytes`, `read_tenant_private_bytes`, `issue_scoped_download_token`, `verify_scoped_download_token`) into `apps.core.storage`.
  2. Extended `AIServiceGateway` (`apps.ai_gateway`) with `generate_round1_questions`, `build_round1_followup_question`, and `evaluate_round1_interview` (`compute_round1_weighted_score`), enforcing scrubbed CV text (zero demographic attributes) and ignoring embedded prompt-injection directives.
  3. Candidate slot booking and single reschedule (`reschedule_count < 1`) use `select_for_update()` locking to prevent double-booking and dispatch email/WhatsApp calendar notifications with MySQL-safe hashed idempotency keys; `record_interview_no_show` enforces 1st miss -> `no_show_retry` + automated reminder and 2nd miss -> `ApplicationStatus.NO_SHOW`.
  4. Recording uploads strictly fail (`403`) unless `"I agree"` `ConsentRecord(consent_type="recording")` is active and unwithdrawn; withdrawing consent immediately halts client `MediaRecorder` capture. Private recording downloads require `recordings.read` (`Management` excluded `403`, `Interviewer` restricted to `assigned` interviews) and log `AuditLog(action="interview.recording_viewed")`.
- **Consequences:** End-to-end Round 1 scheduling, consented voice/video capture, adaptive follow-ups, and exact `35/25/20/10/10` scoring enforce strict tenant/RBAC isolation and MySQL 8 schema integrity.

### ADR-013: Phase 7 Round 2 Coding & Practical Assessments, Isolated Judge0 Adapter & Local Monaco Bundle
- **Context:** Brief Section 5 Step 11, Section 6.3, Section 10 Test 6, and `AGENTS.md` §2/§10 require role-based Round 2 coding, debugging, real-time, and project tasks across 10 engineering tracks (`Frontend`, `Backend`, `Full Stack`, `Python`, `Java`, `Data Analytics`, `AI/ML`, `Cloud`, `Testing`, `Others`), browser Monaco Editor, self-hosted Judge0 sandbox execution (zero candidate code executed inside Django or host shell), `>= 60%` pass rule, copy/paste + tab-switch tracking, and intra-tenant code plagiarism flagging.
- **Decision:**
  1. Implemented `apps.assessments` (`assessments`, `coding_problems`, `test_cases`, `assessment_attempts`, `submissions`, `execution_results`, `plagiarism_findings`) with staff vs candidate serializer isolation (reference solutions and hidden test cases stripped from all candidate endpoints).
  2. Built `apps.assessments.judge0` enforcing SSRF validation on `JUDGE0_API_URL`, base64-encoded REST submissions with `enable_network=False`, `cpu_time_limit=2.0`, `memory_limit=128000` in `sandbox`/`live` modes, and a static `ast.parse`/safety-pattern `mock` evaluator when no external Judge0 instance is provisioned—prohibited from ever calling `exec`, `eval`, or `subprocess`.
  3. Built `apps.assessments.plagiarism` comparing comment-stripped structural and token 3-gram similarity strictly within one `company_id` against other candidates (skipping unmodified `starter_code`), flagging matches `>= 75%` and recording human review feedback via `assessment.attempt_reviewed` audit logs.
  4. Configured `@monaco-editor/react` + `monaco-editor` using local Vite worker bundling (`CodeEditorPane.tsx`, plus Accessible Text Mode toggle) so the workspace loads offline with zero external CDN reliance.
- **Consequences:** Candidates run sample cases safely and submit all 4 task formats cleanly with zero host execution risk, automated `ROUND_2_PASSED` progression at `>= 60%`, and full copy/paste + plagiarism traceability.

### ADR-014: Phase 8 M7 Client Portal Isolation, Hire Confidence Synthesis & Mandatory Reasoned HR Decisions
- **Context:** Brief Section 5 Steps 12–13, Section 6.3, Section 7, Section 10 Test 7, and Question `Q-003` require agency clients to raise job requests, approve pending agency jobs, review **only explicitly shared candidates**, keep recordings/transcripts restricted unless explicitly permitted, post comments and approve/reject decisions; and require HR interviewers/managers to review full candidate history + one-page AI **Hire Confidence report** (`module="hr_decision"`), schedule HR interviews with Microsoft Teams / Google Meet links, and save final decisions (`Selected`, `Rejected`, `On hold`) **only with both feedback notes and a written decision reason**.
- **Decision:**
  1. Implemented `apps.hiring` (`clients`, `client_users`, `client_job_requests`, `shared_candidates`, `client_feedback`, `hire_confidence_reports`, `hr_interviews`, `hr_feedback`) strictly isolated by `company_id`, with `ClientPortal` endpoints gated exclusively via `IsClientPortalUser` and scoped to the caller's `ClientOrganization` / `SharedCandidateRecord` (`404` on any unshared or cross-tenant ID).
  2. Closed `Q-003` with default `allow_recording_access = False` on both `ClientOrganization` and `SharedCandidateRecord`; `/api/v1/client/shared-candidates/<share_id>/recording/` returns `403` and logs `AuditLog(action="client.recording_access_denied")` unless enabled by an authorized recruiter/HR manager, and logs `client.recording_viewed` whenever permitted.
  3. Extended `AIServiceGateway.generate_hire_confidence_report` (`apps.ai_gateway`) to synthesize Screening (`20%`), Aptitude (`15%`), Integrity (`10%`), AI Round 1 (`25%`), Round 2 Practical (`30%`), and Client approval signals into a `0–100%` score, recommendation band, strengths, and risks/gaps while stripping protected attributes and persisting `AIEvaluation(module="hr_decision")`.
  4. Added `HRInterview` Teams/Google Meet scheduling (`apps.hiring.adapters` wrapping `MicrosoftGraphAdapter` and `GoogleCalendarAdapter` with honest `mock`/`live` mode reporting) transitioning applications to `hr_interview`, and enforced RBAC permission `interviews.approve` (held strictly by `HR Manager` by default) plus mandatory non-blank `feedback_notes` AND `decision_reason` in `HRFinalDecisionView` before saving `selected`, `rejected`, or `on_hold`.
- **Consequences:** Clients cannot enumerate unshared agency candidates or bypass recording consent controls, AI Hire Confidence remains advisory with full multi-round traceability, and non-HR staff (`Recruiter`, `Admin`, `Interviewer`, `Management`, `Client`) cannot finalize selection outcomes.

### ADR-015: Phase 9 M7 Offer Letters, Honest WeasyPrint Runtime Detection, OTP Acceptance & 7-Document Onboarding
- **Context:** Brief Section 5 Steps 14–16, Section 6.3, Section 10 Test 8–9, and `AGENTS.md` §2/§8 require reusable offer templates, encrypted annual INR CTC breakup, mandatory `HR Manager` (`offers.approve`) gate before sending, WeasyPrint PDF generation, editable validity period defaulting to 7 days (`CompanySettings.offer_validity_days`) with Day-5 reminder & post-Day-7 auto-expiry, candidate single-use hashed email OTP acceptance/decline capturing `accepted_at` + `accepted_ip`, next-best replacement suggestions on decline or not-joined, 7 mandatory onboarding document slots (`id_proof`, `address_proof`, `education_certificate`, `experience_relieving`, `last_payslips`, `bank_details`, `photo`) with encrypted bank/ID references, mandatory reason on HR rejection with candidate re-upload support, joining confirmation (`onboarding.approve`), and read-only Client Portal offer visibility without CTC/IP/KYC leakage.
- **Decision:**
  1. Implemented `apps.offers` (`offer_templates`, `offers`, `offer_otp_challenges`, `onboarding_documents`, `onboarding_records`) with encrypted `ctc_breakup_encrypted` and `sensitive_metadata_encrypted` (`encrypt_pii` / `decrypt_pii`, plus last-4 masking for display) and hashed single-use `OfferOTPChallenge` codes (never logged in plaintext).
  2. Built `apps.offers.pdf.render_offer_letter_pdf` using `weasyprint==70.0` when native GTK/Pango shared libraries are installed (`pdf_render_mode="live"`), while transparently falling back to an internal multi-line `%PDF-1.4` binary writer (`pdf_render_mode="mock"`) on hosts without `libgobject-2.0-0` (such as local Windows workstations); `get_integration_statuses()` checks actual native runtime loading cleanly inside `try/except (ImportError, OSError)` so `/api/v1/system/status/` reports `weasyprint_pdf` honestly (`configured_mode="live"`, `effective_mode="mock"`).
  3. Replaced `<iframe sandbox="" srcDoc>` letter previews in `OffersPage.tsx` and `CandidateOfferPage.tsx` with a shared XSS-safe React JSX component (`OfferLetterPreview.tsx`) eliminating `about:srcdoc` console warnings and rendering readable compensation tables across mobile (`390x844`) and tablet (`768x1024`) viewports.
  4. Implemented Celery tasks (`offers.send_offer_notification`, `offers.process_reminders_and_expiry`, `offers.send_joining_reminders`) with hashed idempotency keys and tenant isolation guards, plus ranked `suggest_next_best_candidates` fallbacks and `CandidateTimelineView` events across offer & onboarding stages.
- **Consequences:** All offer approvals, OTP acceptances, encrypted KYC/CTC storage, PDF downloads, document rejections/re-uploads, and Day-1 joining confirmations operate cleanly across MySQL 8 and Windows/Linux environments with honest integration telemetry and zero host-runtime blocking.

---

## Unresolved Questions & Ambiguities in Brief (Requiring PM / User Confirmation)

| ID | Topic | Ambiguity / Conflict | Proposed Default (Until Confirmed) | Target Phase |
|---|---|---|---|---|
| Q-001 | `team` RBAC Scope | Brief Section 4A `role_permissions` table lists `scope (all / team / own / assigned)`, whereas the user role summary mentions `own` and `assigned` without defining team membership structure. | Add an optional `team` / `department` and `reports_to` field on Staff profiles in Phase 1; treat `team` as users sharing the same department/manager when assigned, otherwise fall back to `own`. | Phase 1 |
| Q-002 | Cost-per-Hire Inputs | Brief Section 7.2 requires `cost-per-hire` on the dashboard, but no table defines recruitment expenses (job board spend, agency fee, recruiter cost, AI token spend). | Add a lightweight `recruitment_costs` ledger per job/source (plus automated `ai_evaluations` token cost rollup) in Phase 2/10, and surface the exact formula in analytics tooltips. | Phase 2 / 10 |
| Q-003 | Client Access to Recordings | Brief Table 4A states `Recordings and transcripts` for Client: `R (if allowed)`. | Add an explicit per-company and per-job boolean `allow_client_recording_access` (default `False` for privacy) configurable by Admin/HR Manager and audited on every view. | Phase 8 |
| Q-004 | Super Admin Tenant Access | Brief `roles` table defines `Super Admin for our support team`, distinct from tenant `Admin`. | Keep `Super Admin` strictly platform-support scoped (health, tenant provisioning, audit metadata) without unlogged access to candidate PII/recordings; require explicit support-session audit entry if troubleshooting is ever enabled. | Phase 1 |
| Q-005 | Browser Phone Detection | Brief Section 6.2 lists `phone detected` among browser proctoring violations alongside MediaPipe face detection. | Implement client-side MediaPipe / TFJS object-detection hook (best-effort browser check) + frame snapshot capture for recruiter verification, never triggering automated rejection. | Phase 5 |
