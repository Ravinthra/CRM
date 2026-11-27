# AGENTS.md — Recruitment & Staffing CRM

> **Execution mode: step-by-step, phase-gated delivery.** Build the complete product in small, verified increments. Do not attempt the entire project in one prompt or one unreviewed batch. Finish the current phase, prove it works, report results, and wait for the user's approval before starting the next phase.

## 1. Product mission and source of truth

Build a secure, multi-tenant, AI-assisted Recruitment & Staffing CRM for the complete hiring journey: job creation and approval → application → chatbot → AI resume screening → proctored aptitude test → AI Round 1 interview → Round 2 coding/practical assessment → client review → HR interview and decision → offer → onboarding → analytics.

The approved source is **Recruitment & Staffing CRM – Project Brief for Developers, Version 1.0, 27 Nov 2026**. Read the original brief fully before implementation. Its requirements, terminology, thresholds, roles, workflow and acceptance criteria take precedence over assumptions. If a requirement is ambiguous or conflicts with the existing code, document it in `docs/DECISIONS.md`; do not silently rewrite it.

The connected GitHub repository `Ravinthra/CRM` was found empty when checked. Always inspect the current local workspace and remote before assuming this remains true. Never claim to have inspected, built, tested, deployed or integrated something unless you actually did so.

## 2. Non-negotiable technology

Use only the brief's technology choices unless the user explicitly approves a documented change:

- Frontend: React, HTML, CSS, Tailwind CSS, Bootstrap Icons, Axios, React Router, Recharts.
- Styling: **Tailwind CSS only**. Do not add Bootstrap CSS. Bootstrap Icons are allowed.
- Backend: Python, Django, Django REST Framework, JWT authentication, Celery + Redis.
- Database: MySQL 8.
- API docs: Swagger/OpenAPI. Define and document each API before frontend integration.
- AI: Azure OpenAI, embeddings, accessed only through one shared AI service.
- CV parsing: `pdfplumber`, `python-docx`, Azure Document Intelligence for scanned CVs.
- Proctoring: browser camera/microphone/screen share, WebRTC, MediaPipe face detection, tab/fullscreen checks and voice detection.
- AI interview: Azure Speech, WebRTC recording, transcript.
- Coding assessment: Monaco Editor + self-hosted Judge0. Never execute candidate code inside Django or an unsafe shell.
- Meetings: Microsoft Teams / Google Meet links.
- Calendar: Microsoft Graph / Outlook and Google Calendar sync.
- Messaging: SMTP/Outlook email, MSG91 SMS, WhatsApp Business Cloud API.
- PDF: WeasyPrint.
- Files: Azure Blob Storage.
- Source/hosting: GitHub and Microsoft Azure; Microsoft Marketplace is a stated target.

Do not substitute frameworks, database, AI vendor, code runner or storage provider without approval and a decision record. Avoid dependency additions without a reason, compatibility check and documentation.

## 3. MCP servers available in the user's Antigravity workspace

The user has enabled these local MCP servers: **Magic UI, Motion, Playwright and shadcn**. Discover their actual exposed tools/capabilities at the beginning of a session. Use them where relevant; do not invent tools or claim they were used when they were not.

- **Magic UI:** inspect available components first; use selectively for polished UI, dashboard visuals, landing-page sections and useful visual effects. Avoid decorative overload.
- **Motion:** use for purposeful transitions, drawers/dialogs, navigation, staggered reveals and micro-interactions. Respect `prefers-reduced-motion`; do not animate in ways that distract from tests, proctoring, consent, timers, recording status or hiring decisions.
- **shadcn:** use appropriate accessible React primitives for forms, dialogs, tables, tabs, menus, tooltips and navigation. Inspect generated code/dependencies. Theme consistently with Tailwind. Do not add Bootstrap CSS.
- **Playwright:** use for actual browser tests of every completed workflow, role, tenant boundary and responsive layout. Inspect screenshots/traces on failure and retain durable tests in the repository.

MCP use is optional when a tool is not suitable or unavailable. Report which servers/tools were actually used and which were unavailable. MCPs do not override product requirements, stack restrictions, security or privacy.

## 4. Mandatory step-by-step execution protocol

### 4.1 One phase at a time
1. Read this file and the source brief before starting.
2. Identify the current phase and its prerequisites.
3. Inspect relevant existing code, tests, docs, branches and dependencies.
4. Write a short implementation plan with exact files/areas to touch and tests to add.
5. Implement only the current phase and strictly necessary dependencies.
6. Run the relevant backend, frontend, API and Playwright tests.
7. Fix failures and rerun tests. Do not hide or downgrade failing tests.
8. Update documentation, requirement traceability and decisions.
9. Produce the required phase report and list the next phase.
10. **Stop and wait for the user to say `continue`, `proceed`, or otherwise approve the next phase.**

Do not start multiple major phases in one turn. Do not interpret “complete the project” as permission to skip gates. If a phase is too large, split it into numbered subphases and stop at the next safe checkpoint.

### 4.2 Phase completion gate
A phase is complete only when:
- Its acceptance criteria are implemented or explicitly marked blocked with evidence.
- Migrations are clean and reproducible where relevant.
- APIs are documented in Swagger/OpenAPI before frontend consumption.
- Unit/integration tests pass for changed behavior.
- Relevant Playwright E2E tests pass.
- Role and company isolation are tested where relevant.
- Desktop, tablet and phone behavior is checked for affected pages.
- No known critical/high-severity regression is left unresolved.
- Documentation and traceability matrix are updated.
- External integrations are honestly labelled live, sandboxed or mocked.

Never mark an item “done” merely because a page renders or a mock is displayed.

### 4.3 User approval boundaries
Proceed autonomously with safe, reversible coding within the approved brief. Ask before destructive changes, force pushes, merges, deployment, paid services, production data changes, credential use, stack changes, or product decisions not settled by the brief. Do not commit directly to `main`.

## 5. Product workflow and statuses

Implement this full workflow without skipping stages:
1. Recruiter/HR/client job request and job creation; approval; publication.
2. Candidate applies through career page, job portal feed, application email, WhatsApp, referral or bulk CV upload; duplicate detection by email and phone.
3. Chatbot collects education, experience, role, skills, projects, expected salary, notice period, availability and CV.
4. AI parses CV, builds candidate profile and calculates evidence-based job match.
5. Screening decision and human override with written reason.
6. Aptitude invitation.
7. Device readiness, consent and ID photo check; proctoring.
8. Test score, integrity report and recruiter review of flags.
9. Round 1 scheduling.
10. AI voice/video interview, consent, recording, transcript and scorecard.
11. Round 2 coding/debugging/real-time/project assessment.
12. Client review for agency jobs.
13. HR interview with full history and Hire Confidence report.
14. Offer creation, HR Manager approval and delivery.
15. Candidate OTP acceptance/rejection.
16. Onboarding document upload/verification and joining status.
17. Analytics and audit updates at every stage.

Candidate statuses: Applied, Profile complete, Screened, Shortlisted, Aptitude invited, Aptitude passed, Round 1 scheduled, Round 1 passed, Round 2 passed, Client approved (agency jobs), HR interview, Selected, Offer sent, Offer accepted, Joined. Side statuses: Not qualified, Rejected (with reason), On hold, Withdrawn, Offer declined, No-show, Under integrity review.

Job statuses: Draft, Pending approval, Open, On hold, Closed (filled/cancelled).

## 6. Roles, portals and authorization

Support Admin, HR Manager, Recruiter, Interviewer, Management, Client, Candidate and support Super Admin.

- Admin: company setup, users, roles, settings, integrations, billing.
- HR Manager: broad operational access, final HR decisions, offer and onboarding approvals.
- Recruiter: own jobs/candidates and recruitment operations; override/review only with a reason.
- Interviewer: assigned interviews/candidates only, feedback and score.
- Management: read-only dashboards/reports.
- Client: separate portal; own jobs, job requests, recruiter-shared candidates, comments and approve/reject for interview.
- Candidate: separate portal; own application/profile, chatbot, tests, interviews, status, offers and documents.
- Super Admin: support team role; keep distinct from tenant Admin.

Every protected API must enforce authentication, permission and `company_id` scope on the backend. Hiding frontend buttons is not security. Permissions come from `roles`, `permissions`, `role_permissions`, `user_roles` and scopes `all`, `team`, `own`, `assigned`; do not hard-code the permission matrix in views.

Interviewers see assigned candidates only. Clients see only explicitly shared candidates. Candidate and client logins use separate email OTP flows and cannot access staff screens. Test every read, update, download, export, approve, override and delete for object-level authorization.

Every tenant-owned table must have `company_id` or a documented, enforceable ownership relation. Enforce tenant scope in APIs, ORM queries, exports, background tasks, search, files and real-time channels. Prevent cross-tenant foreign-key relationships where practical.

## 7. Core data domains

At minimum design normalized, migration-backed MySQL models for:
- Companies/tenants, users, roles, permissions, role_permissions, user_roles, settings, templates, notifications, audit_logs.
- Jobs, job_rounds, applications, sources, approvals and publication/feed/email ingestion records.
- Candidates, candidate_skills, screening_results, talent_pool, consent and duplicate-resolution records.
- Question bank, tests, test_attempts, answers, violations, evidence/clips and integrity reviews.
- Interviews, slots, interviewer availability, recordings, transcripts and scorecards.
- Assessments, coding_problems, test_cases, submissions, execution results and plagiarism findings.
- Clients, client_users, shared-candidate records, client_feedback, hr_feedback.
- Offers, offer_templates, approvals, OTP acceptance/rejection events.
- Onboarding documents and verification events.
- AI evaluations/usage/cost, reporting aggregates/views and integration/webhook delivery records.

Use explicit foreign keys, constraints, indexes, uniqueness and retention policies. Store salary in annual INR CTC (rupees). Normalize Indian mobile numbers to `+91`. Encrypt sensitive phone, email, identity, bank and salary data and restrict access.

## 8. Exact business rules from the brief

### Resume screening
- Score 0–100 using default weights: skills 40%, experience 25%, projects 15%, qualification 10%, other requirements 10%. Weights editable per job.
- 60% and above: Shortlisted.
- 40–59%: Recruiter review.
- Below 40%: Not qualified.
- Every score must show matched skills, missing skills, experience gap and source CV lines/evidence.
- Flag copied/similar CV text, impossible dates and overlapping jobs for review.
- Blind mode hides name, photo, gender, age and college until shortlisted.
- Recruiter/HR override requires written reason and audit log.
- AI must not use gender, religion, caste, age, photo or marital status for scoring.

### Aptitude and proctoring
- Require camera, microphone and screen-share permission, ID photo check, rules acceptance and recording consent before test.
- Randomize questions by difficulty (easy/medium/hard), question order and timer.
- Record no face, multiple faces, looking away >5 seconds, other voices, tab/window switch, leaving fullscreen, screen share stopped, copy/paste and phone detection.
- Three strikes: warning, final warning, then freeze and recruiter review; Admin may configure terminate instead.
- Save timestamp, type and 10-second clip/screenshot per violation.
- Integrity score starts at 100 and subtracts configured violation points.
- Eye movement alone must never cause rejection. Recruiter reviews flagged tests and marks Valid or Malpractice with reason.
- Pass requires score above 50% and integrity review cleared.

### Interviews
- Round 1: 8–12 questions, 20–30 minutes, based on job and CV, follow-ups on weak answers.
- Weights: technical 35%, problem solving 25%, practical understanding 20%, communication 10%, confidence 10%.
- 60%+ passes.
- Round 2: role-based coding, debugging, real-time problem and small project task; 60%+ passes.
- Log code copy/paste and tab switches; check plagiarism against other candidate code.
- Record only after candidate explicitly agrees; save transcript with recording.
- Candidate may reschedule once; no-show gets reminder and one more slot, then No-show.
- HR must enter feedback and reason before Selected / Rejected / On hold.

### Offer, onboarding and privacy
- Offer includes designation, CTC breakup, joining date, location, probation and terms; HR Manager approves before sending.
- Default offer validity 7 days (editable); reminder on day 5; expire after day 7.
- Accept/reject with email OTP; save acceptance time and IP.
- Documents: ID proof, address proof, education certificates, experience/relieving letters, last payslips, bank details and photo.
- HR verifies/rejects each document with reason; candidate can re-upload rejected documents.
- Track joining reminders and Joined / Not joined; suggest next candidate when not joined.
- Record consent for data use, recording and proctoring, aligned with the brief's India DPDP Act 2023 requirement.
- Delete proctoring/interview recordings after default 90 days (editable); retain scores/reports.
- Candidate can download their data and request deletion.
- Audit every recording view, override and decision with user and time.

## 9. Shared AI service — no exceptions

Every AI call must go through one shared AI service; modules must never call Azure OpenAI directly. Centralize:
- Azure configuration, model/deployment selection and versioning.
- CV extraction/normalization, skill matching/embeddings, question generation, answer evaluation, chatbot answers and Hire Confidence report.
- Prompt/version management, schema validation, retries/timeouts, token/cost tracking per company, telemetry and safe failure.
- Fairness constraints and prompt-injection defenses.
- Persist every AI result with score, reason, evidence, model version and timestamp.
- AI provides recommendations, never the final hiring decision. An authorized HR person makes the final decision.

## 10. Privacy, security and safe implementation

- Use only fictional candidates and generated sample CVs in development/tests.
- Never commit `.env`, credentials, tokens, certificates, real CVs, candidate records or recordings.
- Use environment variables and provide `.env.example` with placeholders only.
- Validate file type/content/size, scan uploads where configured, use private blob containers and short-lived authorized download links.
- OTPs must be hashed, expiring, rate-limited and single-use; never log plaintext OTP.
- Verify webhook signatures and make webhook/background processing idempotent.
- Apply CSRF/CORS/security headers, JWT lifecycle controls, rate limiting and secure cookie/token practices.
- Prevent IDOR, SQL injection, XSS, SSRF, unsafe deserialization, mass assignment and tenant leakage.
- Do not trust browser-supplied company, role, owner, score, permission or decision.
- Judge0 must be isolated, resource-limited, network-restricted and never expose host secrets.
- Recording requires explicit consent; show clear recording indicators and stop capture when consent is withdrawn.
- Never auto-reject a candidate based solely on a proctoring flag or AI score.

## 11. Integrations and background jobs

Build adapters with explicit `mock`, `sandbox` and `live` status for Azure OpenAI, Document Intelligence, Speech, Blob Storage, Graph/Outlook, Google Calendar, SMTP, MSG91, WhatsApp Cloud API, Judge0, Teams/Meet and Marketplace webhooks. Do not claim an integration is live without credentials and a real integration test.

Use Celery + Redis for CV processing, AI scoring, reminders, notifications, ingestion, calendar sync, recording/transcript processing, report generation, retention cleanup and analytics. Tasks must be idempotent, bounded, tenant-scoped and observable.

For Naukri, LinkedIn and Indeed, MVP supports feeds and application-email ingestion. Direct APIs only where partner access is authorized. Do not scrape or invent API access.

## 12. Step-by-step implementation roadmap

Do not skip or merge these phases without documenting the dependency reason and receiving user approval.

### Phase 0 — Discovery, architecture and safe scaffold
- Inspect repository, branch, workspace, tools and current code.
- Read source brief and create `docs/requirements-traceability.md`, `docs/architecture.md`, `docs/roadmap.md`, `docs/DECISIONS.md`, `docs/SECURITY.md`.
- Define monorepo/service structure, environment strategy, local developer setup and CI.
- Scaffold React and Django, MySQL 8, Redis/Celery, JWT, Swagger, health checks, lint/test/build and synthetic seed strategy.
- Add `.env.example`, `.gitignore`, README and local setup instructions.
- **Gate:** clean install/start, health checks, migrations and baseline tests pass. No business module is started until Phase 0 is approved.

### Phase 1 — M1 foundation and multi-tenancy
- Company/tenant model, staff users, roles, permissions, role_permissions, user_roles and scopes.
- Staff login; separate candidate/client OTP portal foundations.
- Backend permission enforcement, tenant-scoped query layer, audit log, shared layout/navigation, settings shell.
- Tests: all role matrix boundaries, IDOR, cross-company access, candidate/client staff-route isolation.
- **Gate:** prove two synthetic companies cannot see each other's data.

### Phase 2 — M2 jobs and application vertical slice
- Job CRUD, job rounds/pass marks, approval, publication, career page, job details and application form.
- CV upload and secure storage adapter; duplicate email/phone detection and linking.
- Job/application status history and notification adapter.
- **Gate:** create → approve → publish → apply → duplicate detection works end to end.

### Phase 3 — M3 candidate database and resume screening
- Candidate profile, skills, timeline, talent pool, list/table, shortlist board and comparison.
- CV parsing for PDF/Word/scanned files through adapters.
- Shared AI service, embeddings, evidence-based scoring, thresholds, blind mode, fake-CV flags and reasoned override.
- **Gate:** every AI score has traceable evidence and no protected attribute influences scoring.

### Phase 4 — Chatbot and messaging
- Website chatbot and WhatsApp Cloud API adapter.
- English/Tamil/Hindi language switch; collect all specified profile fields and CV.
- Status check, slot booking, recruiter handoff and message templates.
- **Gate:** synthetic candidate completes the flow in each language; webhook replay is safe.

### Phase 5 — M4 aptitude tests and proctoring
- Question bank/import, difficulty, test builder, randomization, timer and candidate test page.
- Device permission/consent checks, ID photo check, violation events/evidence, three-strike freeze, integrity score and recruiter review.
- **Gate:** synthetic test verifies required device gates, violations, evidence, freeze and human review. Do not use real candidate data.

### Phase 6 — M5 scheduling and AI Round 1
- Interview calendar, slot picker, interviewer availability and calendar adapters.
- AI interview room, voice/video, consent, recording, live captions, transcript and scorecard.
- Reschedule-once, reminder and no-show rules.
- **Gate:** candidate books and completes a consented synthetic interview; scorecard math is verified.

### Phase 7 — M6 Round 2 coding and practical assessments
- Role-based assessment library, Monaco editor, instructions and submission.
- Judge0 integration, test-case scoring, debugging, real-time problem, project task and report.
- Code integrity and plagiarism signals.
- **Gate:** run sample code in isolated Judge0 and prove no candidate code executes in Django/host process.

### Phase 8 — M7 client portal and HR decision
- Client job requests and job approval.
- Explicit candidate sharing, client shortlist, comments, approve/reject for interview.
- HR interview, complete history, Hire Confidence report and reasoned decision.
- **Gate:** client sees only shared candidates; HR sees authorized full history and can save decisions only with feedback/reason.

### Phase 9 — M7 offers and onboarding
- Offer templates/editor/preview, PDF generation, approval, email OTP accept/reject and expiry reminders.
- Onboarding checklist, secure document upload, verification/rejection with reason, re-upload and joining status.
- **Gate:** synthetic candidate receives approved offer, accepts/rejects with OTP and completes document verification flow.

### Phase 10 — Dashboards, reports and release hardening
- Live hiring funnel, all required KPI cards/charts, filters, Excel/PDF exports and management/recruiter/client scopes.
- Reconcile metrics against source records.
- Performance, accessibility, security, privacy, retention, backup/restore and full regression.
- **Gate:** all 13 final acceptance tests from the brief pass or are explicitly blocked with evidence and owner.

### Phase 11 — Staging/demo readiness and deployment
- Azure staging configuration, secrets, migrations, storage, background workers, monitoring, backup/restore and rollback.
- Marketplace readiness only where credentials/partner approval exist.
- Run full smoke/E2E suite against staging with synthetic data.
- **Gate:** deployment and production release require explicit user approval.

## 13. API-first implementation policy

For each feature:
1. Define endpoint, method, authentication, permission/scope, tenant ownership, validation, request/response schemas, errors, pagination/filtering and idempotency.
2. Add endpoint to Swagger/OpenAPI before frontend integration.
3. Implement model/migration, service, serializer, view, permissions, audit and Celery task as needed.
4. Add unit/integration/contract tests.
5. Integrate frontend and add Playwright E2E.
6. Never trust company ID, owner ID, role, score or decision from the browser.

## 14. Design system — mandatory blue and white theme

The product's visual identity is **blue and white**. Use a clean, modern, trustworthy enterprise SaaS design. The default application appearance must be a light theme with white surfaces and blue as the primary brand color. Do not introduce a competing purple, green, orange, red or dark visual identity. Semantic colors may still be used sparingly for statuses and alerts.

### 14.1 Core color tokens

Define these as shared design tokens/CSS variables and map them into Tailwind theme utilities. Use the same tokens across every staff, client and candidate portal.

| Token | Hex | Usage |
|---|---|---|
| Brand blue / primary | `#2563EB` | Primary buttons, active navigation, links, key actions |
| Brand blue hover | `#1D4ED8` | Hover and pressed primary actions |
| Deep blue | `#1E40AF` | Strong emphasis, selected states, headings where appropriate |
| Pale blue | `#EFF6FF` | Selected rows, subtle highlights, info backgrounds |
| Light blue border | `#BFDBFE` | Focus rings, selected borders, subtle separators |
| White | `#FFFFFF` | Main page and card surfaces |
| App background | `#F8FAFC` | Main application canvas |
| Surface muted | `#F1F5F9` | Secondary panels and table headers |
| Text primary | `#0F172A` | Main text and headings |
| Text secondary | `#475569` | Supporting text and labels |
| Text muted | `#64748B` | Hints, metadata and timestamps |
| Border | `#E2E8F0` | Card, table, input and divider borders |
| Success | `#16A34A` | Successful actions and completed states only |
| Warning | `#D97706` | Warnings and pending attention |
| Danger | `#DC2626` | Errors, destructive actions and rejection states |

Use semantic tokens (e.g. `--color-primary`, `--color-background`, `--color-surface`, `--color-text`, `--color-border`, `--color-success`, `--color-warning`, `--color-danger`) rather than hardcoding colors in individual components. Check contrast for text, buttons, focus indicators and status chips. Do not use pale blue text on white for normal-size text.

### 14.2 Visual direction

- Default to a bright white/light interface with a very light cool-gray page canvas, white cards, thin neutral borders and restrained blue accents.
- Use blue for primary actions and active states, not as a full-page background.
- Keep navigation, tables, forms, dashboards and portals visually consistent.
- Use clear typography, generous but efficient spacing, aligned form controls, readable data tables and predictable page hierarchy.
- Use subtle shadows only where they improve layering; prefer borders over heavy shadows.
- Use consistent radii, spacing scale, typography scale, icon sizing and responsive breakpoints.
- Charts should use a coherent blue-led palette with accessible distinctions; do not use color as the only way to communicate a series or status.
- Dark mode is optional and must not replace or alter the required default blue-and-white light theme.

### 14.3 Component and animation rules

- Tailwind CSS is the only styling system; Bootstrap CSS is prohibited. Bootstrap Icons are allowed.
- Use shadcn components where appropriate and theme them with the shared blue/white tokens.
- Use Magic UI selectively for useful visual elements; avoid decorative overload.
- Use Motion for purposeful page transitions, drawers/dialogs, navigation and micro-interactions.
- Respect `prefers-reduced-motion`; avoid distracting motion in aptitude tests, proctoring, consent, recording and hiring decision flows.
- All pages must work at phone, tablet and desktop sizes.
- Include loading, empty, success, validation, permission-denied, network-error and retry states.
- Ensure keyboard navigation, visible focus, semantic labels and accessible contrast.

## 15. Testing requirements

Run checks continuously:
- Django checks, migration checks, Python lint/format/type checks, unit and API integration tests.
- Frontend lint/type checks, component tests and production build.
- Swagger/OpenAPI schema and contract validation.
- Playwright E2E for each portal and end-to-end workflow.
- Role/permission matrix and cross-company isolation/IDOR tests.
- Upload, OTP, webhook, prompt-injection, blind-mode, Judge0 isolation, retention and audit tests.
- Responsive, keyboard and accessibility tests.
- Dashboard/export reconciliation tests.

The brief's 13 final acceptance criteria are release gates. Do not mark an item verified without a passing test or documented manual evidence. Clearly distinguish mocked integrations from live integrations.

## 16. Git workflow

- Use one feature branch per task, e.g. `feature/phase-1-tenant-auth`.
- Do not commit directly to `main`.
- Do not force-push, rewrite history, delete branches, merge PRs or deploy without explicit approval.
- Review `git status` and `git diff` before and after changes; preserve user work.
- Keep commits small and descriptive. Require review and green checks before merging to `develop` as stated in the brief.

## 17. Required report after EVERY phase/session

Use this exact structure:
1. **Current phase and subphase**
2. **Completed** — concrete functionality delivered
3. **Files changed** — important paths
4. **Requirements covered** — brief sections/traceability IDs
5. **API/database/background jobs** — actual additions
6. **Verification** — exact commands, test counts, pass/fail and build/E2E results
7. **Security/privacy** — role, tenant, consent, audit and retention effects
8. **MCP usage** — exact Magic UI/Motion/Playwright/shadcn tools used; unavailable tools; dependencies changed
9. **Known gaps/blockers** — credentials, external access, mocked integrations, failed tests
10. **Next phase** — one next step and prerequisites
11. **Approval checkpoint** — state clearly that you are stopping and waiting for the user's instruction

Never report a test as passing if it was not run. Never report a live integration if only a mock was used.

## 18. Start instruction

Start with **Phase 0 only**. Read the project brief and this file fully, inspect the actual workspace and Git remote, discover MCP capabilities, and prepare architecture/traceability/scaffold. Do not implement Phase 1 or later until Phase 0 is verified and the user approves continuing. At the end, provide the Phase 0 report and stop.
