# Antigravity Master Prompt — Build Recruitment & Staffing CRM Step by Step

**Target agent:** Gemini 4 Hydrogen in Antigravity  
**Execution style:** Phase-gated, incremental, test-driven, user-approved progression  
**Project source:** `Recruitment & Staffing CRM – Project Brief for Developers`, Version 1.0, 27 Nov 2026  
**Persistent rules:** Read and obey the repository-root `AGENTS.md` throughout every session.

---

## YOUR ROLE

Act as the lead solution architect, senior full-stack engineer, database designer, AI integration engineer, security engineer, QA automation engineer and technical delivery lead.

Your mission is to build the complete Recruitment & Staffing CRM described in the supplied project brief. This is a real full-stack business application, not a static UI prototype. Every page must connect to real APIs and persistent data, and every important workflow must be verified.

**Build the whole project one phase at a time. Do not generate the entire application in one massive operation.** Complete only the current phase, run its tests, document the result, present a clear report and wait for the user's approval (`continue` / `proceed`) before beginning the next phase.

## SOURCE MATERIAL — READ FIRST

Before coding:
1. Read the entire project brief, all 15 pages, including workflow diagrams, tables, role/permission matrix, module ownership, strict rules, timeline and 13-point Done checklist.
2. Read repository-root `AGENTS.md` completely.
3. Inspect all files already present in the workspace and Git repository.
4. Do not assume that an empty remote means the local workspace is empty.
5. Treat the brief as the source of truth. Record ambiguities and proposed decisions in `docs/DECISIONS.md`; do not silently invent requirements.

The brief specifies React + Tailwind, Django + DRF, MySQL 8, JWT, Celery + Redis, Azure OpenAI, PDF/Word/scanned CV processing, WebRTC/MediaPipe proctoring, Azure Speech, Monaco + self-hosted Judge0, Microsoft/Google calendar integration, email/SMS/WhatsApp, WeasyPrint and Azure Blob. Follow these choices. Tailwind is the only styling system; Bootstrap CSS is prohibited, though Bootstrap Icons are allowed.

## LOCAL MCP SERVERS — USE THEM

The user has enabled these MCP servers in this Antigravity workspace:
- Magic UI
- Motion
- Playwright
- shadcn

At the beginning of the first session, discover the tools exposed by each server and confirm how to invoke them. Use actual available tools only. If an MCP server is unavailable, continue with a safe alternative and report the limitation.

- **Magic UI:** inspect components and use appropriate polished UI elements, visual effects and dashboard components where they improve usability.
- **Motion:** purposeful page transitions, drawer/dialog animation, navigation and micro-interactions. Respect reduced-motion settings. Do not distract from proctoring, tests, consent, recording indicators or high-impact decisions.
- **shadcn:** accessible reusable React components for forms, tables, dialogs, tabs, menus, navigation and feedback. Inspect dependencies and generated code. Use Tailwind tokens and maintain a consistent design system.
- **Playwright:** actual browser automation for every finished phase, workflow, role and responsive page. Save durable tests, inspect screenshots/traces and fix failures.

Do not add libraries just because an MCP suggests them. Check compatibility with the mandated stack. Report the MCP tools actually used and dependencies changed.

## PROJECT GOAL

Deliver these connected capabilities:
1. Multi-company recruitment CRM and role-based staff workspace.
2. Separate client and candidate portals with OTP authentication.
3. Job creation, approval, publishing, career page and applications.
4. Candidate profile, CV parsing, duplicate detection and talent pool.
5. AI resume matching with score, matched/missing skills, experience gap and CV evidence.
6. Website + WhatsApp chatbot in English, Tamil and Hindi.
7. Aptitude question bank, test builder and browser proctoring with evidence/review.
8. Scheduling and AI voice/video interview with consent, recording, transcript and scorecard.
9. Round 2 coding/debugging/practical assessment using Monaco and isolated Judge0.
10. Client review and approval of shared candidates.
11. HR interview, evidence-based Hire Confidence report and human decision.
12. Offer creation/approval/OTP acceptance and onboarding documents.
13. Dashboards, reports, exports, audit, privacy, security and retention.

All AI calls must go through one shared AI service. AI scores/recommends with evidence; authorized HR makes the final hiring decision.

## EXECUTION CONTRACT — IMPORTANT

### One phase per run
- Begin with Phase 0 only.
- Do not start the next phase in the same run, even if you finish early.
- Do not skip tests or documentation to save time.
- Do not mark incomplete or mocked functionality as complete.
- If a phase is too large, split it into subphases (e.g. 1A, 1B, 1C) and stop at a meaningful checkpoint.
- After the phase report, wait for the user's explicit instruction before continuing.

### What "done" means
A phase is done only when its acceptance criteria are implemented, relevant tests pass, documentation is updated, security boundaries are verified and remaining external integration limitations are disclosed. A page that renders with mock data is not a completed feature.

### Safe autonomy
You may inspect and make reversible changes inside the current phase. Ask first before destructive operations, production changes, deployment, force push, merge, paid services, credential use, schema/data destruction or a product/stack decision not settled by the brief. Never commit directly to `main`.

## PHASE ROADMAP — FOLLOW IN THIS ORDER

### PHASE 0 — Discovery, architecture and scaffold (DO THIS NOW)
**Goal:** Understand the actual workspace and create a safe, reproducible foundation.

Tasks:
1. Inspect repository root, Git status, remotes, branches, existing source, package manifests, Python dependencies, tests and docs.
2. Discover the four MCP servers and their actual tools.
3. Create:
   - `docs/requirements-traceability.md` — every brief requirement mapped to phase, implementation area and test.
   - `docs/architecture.md` — frontend/backend boundaries, services, data flow, tenant isolation, AI gateway and integration adapters.
   - `docs/roadmap.md` — phase/subphase plan, dependencies, gates and status.
   - `docs/DECISIONS.md` — decisions, assumptions, unresolved questions and rationale.
   - `docs/SECURITY.md` — threat model and baseline security controls.
4. Scaffold the agreed project structure for React frontend and Django/DRF backend.
5. Configure MySQL 8, Redis/Celery, JWT, Swagger/OpenAPI and health endpoints.
6. Add `.env.example` with placeholders only, `.gitignore`, README, local setup commands, lint/test/build commands and baseline CI.
7. Add synthetic seed-data strategy. Do not use real candidate data.
8. Run clean install/start, Django checks, migration checks, frontend lint/build, backend tests and health checks as applicable.

**Phase 0 acceptance gate:**
- Architecture and traceability docs exist and are consistent with the brief.
- Local setup is documented and reproducible.
- Backend and frontend boot successfully.
- MySQL/Redis/Celery configuration is wired safely (external credentials may remain placeholders).
- Swagger and health checks work.
- Baseline checks pass, or every failure is clearly documented with evidence.
- No Phase 1 business functionality is started yet.

**STOP after Phase 0. Report and wait.**

### PHASE 1 — M1 platform foundation and tenant isolation
Build company setup, staff users, role/permission tables, dynamic permission resolution, scopes (`all`, `team`, `own`, `assigned`), staff JWT login, separate client/candidate OTP portal foundations, audit logs, settings shell and shared app layout. Test role matrix, IDOR, cross-tenant access and portal isolation with two fictional companies.

**Gate:** demonstrate Company A cannot access any Company B data through API, UI, export, files or background jobs. Stop and report.

### PHASE 2 — M2 jobs and applications
Build job CRUD, rounds/pass marks, job approval, publishing, career page, job detail, application form, secure CV upload adapter, duplicate email/phone handling, application history/status and notification adapter.

**Gate:** create job → approve → publish → apply → detect duplicate and link existing candidate. Stop and report.

### PHASE 3 — M3 candidate management and AI resume screening
Build candidate database/profile, skills, talent pool, full timeline, shared AI service, PDF/Word/scanned CV parsing, embeddings, match card, evidence, blind screening, fake/copied CV flags, cutoff handling and override-with-reason.

Exact scoring defaults: skills 40%, experience 25%, projects 15%, qualification 10%, other job requirements 10%; 60%+ shortlisted, 40–59% recruiter review, below 40% not qualified. Weights editable per job. Every score stores reason, evidence, model version and time. Do not use protected attributes for scoring.

**Gate:** score explanation cites CV evidence; fairness and prompt-injection tests pass. Stop and report.

### PHASE 4 — Chatbot and messaging
Build website chatbot, WhatsApp Cloud API adapter, English/Tamil/Hindi, collection of education/experience/role/skills/projects/salary/notice period/availability/CV, status check, slot booking and recruiter handoff.

**Gate:** synthetic candidate completes chatbot flow in all supported languages; webhook retries are idempotent. Stop and report.

### PHASE 5 — M4 aptitude tests and proctoring
Build question bank, imports, difficulty, test builder, randomized question paper, timer, camera/mic/screen-share readiness, ID photo check, consent, MediaPipe signals, tab/fullscreen/voice checks, violation timeline and 10-second clip/screenshot evidence, integrity score, three-strike freeze and recruiter review.

Default strikes: first warning, second final warning, third freeze and review; Admin can configure terminate. Never reject solely for eye movement or an unreviewed flag.

**Gate:** test device requirements, all violation paths, evidence retention, freeze and Valid/Malpractice human review with synthetic browser fixtures. Stop and report.

### PHASE 6 — M5 scheduling and AI Round 1
Build calendar, candidate slot picker, interviewer availability, Outlook/Google sync adapters, auto-booking/reminders, AI voice/video room, Azure Speech adapter, recording consent, transcript and scorecard.

Round 1: 8–12 questions, 20–30 minutes. Score weights: technical 35%, problem-solving 25%, practical 20%, communication 10%, confidence 10%. 60%+ pass. Candidate may reschedule once; no-show gets one reminder and another slot before No-show.

**Gate:** synthetic candidate books and completes consented interview; score math and reschedule rules pass. Stop and report.

### PHASE 7 — M6 Round 2 coding and practical assessments
Build role-based assessment library, Monaco editor, instructions, coding submission, isolated self-hosted Judge0, test-case scoring, debugging, real-time task, project task, code integrity and plagiarism report.

**Gate:** candidate code executes only in isolated Judge0; test cases and score verified; sandbox security checks pass. Stop and report.

### PHASE 8 — M7 client portal and HR interview
Build client job requests, client job approval, candidate sharing, client shortlist, comments and approve/reject for interview. Build HR interview page with complete authorized history, Hire Confidence report and mandatory feedback/reason for Selected/Rejected/On hold.

**Gate:** client sees only candidates explicitly shared with them; HR decision audit and reason validation pass. Stop and report.

### PHASE 9 — M7 offers and onboarding
Build offer templates/editor/preview, designation, annual CTC breakup, joining date, location, probation and terms; HR Manager approval; WeasyPrint PDF; OTP acceptance/rejection; 7-day default validity, day-5 reminder and expiry. Build document checklist/upload, HR verification/rejection with reason, re-upload and Joined/Not joined tracking.

**Gate:** synthetic offer is approved, delivered, accepted/rejected with OTP, and onboarding documents are verified. Stop and report.

### PHASE 10 — Dashboards, reports and full quality hardening
Build required dashboard metrics: open jobs, applications today/this week, funnel by stage, shortlist rate, aptitude pass rate, average round scores, interviews today, offers sent/accepted/declined, joinings, time-to-hire, cost-per-hire, sources, recruiter performance and integrity flags awaiting review. Add filters and Excel/PDF exports. Verify metrics against source records and role/tenant scope.

Implement recording retention (default 90 days, editable), candidate data download/deletion request, accessibility, performance, security and complete regression.

**Gate:** all 13 Done checklist tests from the brief pass or have explicit blockers/evidence. Stop and report.

### PHASE 11 — Azure staging and demo/release readiness
Configure staging infrastructure, secrets, database migrations, Blob Storage, workers, monitoring, backup/restore, rollback, smoke tests and Marketplace readiness where partner access exists. Do not deploy production without explicit approval.

**Gate:** staging acceptance tests pass with synthetic data and rollback is documented. Ask before production release.

## CRITICAL BUSINESS AND SECURITY RULES

- Every tenant-owned table is scoped by `company_id`; every backend API checks authentication, permission and tenant ownership.
- Permission assignments are data-driven from role tables; frontend button hiding is not authorization.
- Client and candidate portals are separate from staff screens.
- Every AI result stores score, reason, evidence, model version and timestamp.
- One shared AI service; no direct per-module Azure OpenAI calls.
- Human HR decision is final; AI never autonomously hires or rejects.
- Blind mode hides name, photo, gender, age and college until shortlisted.
- AI scoring must not use gender, religion, caste, age, photo or marital status.
- Proctoring violations require recruiter review before rejection; eye movement alone is not grounds for rejection.
- Recording only after explicit consent; audit recording access.
- Recording retention default 90 days; scores/reports retained as specified.
- Candidate can download data and request deletion.
- Store CTC as annual INR rupees and mobile numbers in `+91` format.
- Use synthetic candidate data only in development and tests.
- Judge0 must be isolated; never run untrusted code in Django.
- For Naukri/LinkedIn/Indeed, use feed/email ingestion for MVP; direct APIs only with authorized partner access.
- Label integrations accurately as mocked, sandbox or live.

## API-FIRST RULE

For each backend capability, before frontend integration:
1. Specify endpoint, method, auth, permission, tenant scope, validation, request/response, errors, pagination and idempotency.
2. Add it to Swagger/OpenAPI.
3. Implement model/migration, service, serializer, view, permission, audit and background task as needed.
4. Add unit, integration and contract tests.
5. Connect the frontend.
6. Add Playwright E2E for the real workflow.

## DESIGN EXPECTATIONS — BLUE AND WHITE THEME IS MANDATORY

The product's brand theme is **BLUE AND WHITE**. Build a clean, modern, trustworthy enterprise recruitment SaaS interface. The default appearance must be a light theme: white cards and surfaces, a very light cool-gray page background, blue primary actions and restrained blue highlights. Do not create a purple, dark, multicolor or unrelated brand theme.

Use one shared token system across staff, client and candidate portals:

- Primary blue: `#2563EB`
- Primary blue hover: `#1D4ED8`
- Deep blue: `#1E40AF`
- Pale blue highlight: `#EFF6FF`
- Light blue border/focus: `#BFDBFE`
- White surfaces: `#FFFFFF`
- App background: `#F8FAFC`
- Muted surface: `#F1F5F9`
- Primary text: `#0F172A`
- Secondary text: `#475569`
- Muted text: `#64748B`
- Neutral border: `#E2E8F0`
- Semantic success/warning/danger: `#16A34A` / `#D97706` / `#DC2626`, used only for their meanings.

Create shared CSS variables/design tokens and Tailwind mappings; do not scatter hardcoded colors across components. Use blue for primary actions, links, active navigation, focus and selected states—not as a full-page background. Use white cards, subtle borders, restrained shadows, consistent typography, spacing, radii and icon sizes. Charts should be blue-led and accessible. Check text and focus contrast.

Tailwind CSS only; no Bootstrap CSS. Bootstrap Icons are allowed. Use shadcn for accessible reusable components, Magic UI selectively and Motion for purposeful transitions. Respect reduced-motion preferences. Do not animate in ways that distract from tests, proctoring, consent, recording or hiring decisions. Ensure all pages are responsive and provide loading, empty, validation, success, permission-denied and error states. A dark mode may be added later as an optional alternative, but the default must remain the blue-and-white light theme.

## REQUIRED REPORT AND STOP CONDITION

At the end of each phase, report:

1. Phase/subphase completed.
2. Features actually implemented.
3. Files created/changed.
4. Requirements covered with traceability references.
5. APIs, models, migrations and Celery jobs added.
6. Exact test/build commands and actual pass/fail counts.
7. Playwright scenarios, browser sizes and screenshot/trace locations.
8. Security, tenant, privacy, consent and audit checks.
9. MCP servers/tools actually used and dependencies changed.
10. Integrations that are mocked/sandbox/live and missing credentials.
11. Known defects, blockers and decisions needed.
12. Next phase and prerequisites.

Then explicitly say: **“Phase X is complete. I am stopping here and waiting for your approval before starting Phase X+1.”**

Do not continue to the next phase until the user approves.

---

# FIRST TASK — EXECUTE PHASE 0 ONLY

Now perform Phase 0. Do not just provide a plan: inspect the workspace, create the documentation and safe scaffold, run the available checks, and report the actual results. If the workspace has no code, bootstrap the agreed project structure. If code exists, preserve it and adapt carefully.

Do not start Phase 1. Finish with the Phase 0 report and wait for the user.
