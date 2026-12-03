# Requirements Traceability Matrix — Recruitment & Staffing CRM

**Source of Truth:** `Recruitment_Staffing_CRM_Requirements.docx` (Version 1.0, Nov 27, 2026; Prepared by Soundarya, PM; Approved by Hari Ram Kishore, MD)  
**Persistent Governance:** `AGENTS.md`  
**Last Updated:** 2026-12-03 (Migration Phase 3 — PostgreSQL / Supabase Parity Verified; see [POSTGRES_MIGRATION_PLAN.md](file:///d:/Rv/IQ/CRM/docs/POSTGRES_MIGRATION_PLAN.md))

---

## 1. Key Product Capabilities (Brief Section 2 & Section 3)

| ID | Brief Section | Requirement Summary | Target Phase | Implementation Area | Verification Strategy | Status |
|---|---|---|---|---|---|---|
| REQ-FEAT-01 | Sec 2 | Unified candidate timeline showing every step, score, recording, and decision | Phase 3, 5, 6, 7, 8, 9 | `backend/apps/candidates`, `frontend/src/pages/CandidateProfilePage.tsx` | API contract tests + Playwright timeline E2E | Implemented (Phases 3–9 Verified) |
| REQ-FEAT-02 | Sec 2, 3 | Every AI result saved with score, reason, matched/missing skills, CV/answer evidence, model version, and timestamp | Phase 3, 5, 6, 7, 8 | `backend/apps/ai_gateway`, `ai_evaluations` | Unit tests for schema persistence + API assertions | Implemented (Phases 3–8 Verified; Mock AI Mode) |
| REQ-FEAT-03 | Sec 2, 6.2 | Proctoring violations saved as 10-second clips/screenshots with timestamp; recruiter reviews before rejection | Phase 5 | `backend/apps/aptitude`, `frontend/src/pages/ProctoringReviewPage.tsx` | Playwright proctoring fixture + recruiter review E2E | Implemented (Phase 5 Verified) |
| REQ-FEAT-04 | Sec 2, 6.3 | AI voice/video Round 1 interview with CV-based questions, recording with consent, transcript, scorecard | Phase 6 | `backend/apps/interviews`, `frontend/src/pages/CandidateInterviewPage.tsx` | Consent/recording integration tests + scorecard math tests | Implemented (Phase 6 Verified; Mock Speech Mode) |
| REQ-FEAT-05 | Sec 2, 6.3 | Round 2 coding/practical test in browser (Monaco) running safely via isolated Judge0 with test-case scoring | Phase 7 | `backend/apps/assessments`, `frontend/src/pages/CandidateAssessmentPage.tsx` | Judge0 sandbox isolation tests + automated test-case scoring | Implemented (Phase 7 Verified; Mock Judge0 Mode) |
| REQ-FEAT-06 | Sec 2, 7.1 | Website + WhatsApp chatbot supporting English, Tamil, and Hindi | Phase 4 | `backend/apps/chatbot`, `frontend/src/components/ChatbotWidget.tsx`, `frontend/src/pages/ChatbotInboxPage.tsx` | Multi-language flow tests (EN/TA/HI) + HMAC/replay webhook tests + Playwright E2E | Implemented (Phase 4 Verified; Mock WhatsApp Mode) |
| REQ-FEAT-07 | Sec 2, 4, 5 | Dedicated Client portal for agency clients to request jobs, review shared candidates, comment, approve/reject | Phase 1, 8, 9, 10 | `backend/apps/hiring`, `backend/apps/offers`, `backend/apps/analytics`, `frontend/src/pages/ClientPortalPage.tsx` | Client portal isolation tests + sharing authorization E2E | Implemented (Phases 1, 8–10 Verified) |
| REQ-FEAT-08 | Sec 2, 6.1 | Blind screening mode hiding name, photo, gender, age, and college until shortlisted | Phase 3 | `backend/apps/candidates`, `frontend/src/pages/ScreeningBoardPage.tsx` | Blind-mode serializer redaction tests + Playwright E2E | Implemented (Phase 3 Verified) |
| REQ-FEAT-09 | Sec 2, 5, 7.1 | One-page Hire Confidence report combining all rounds for HR interview | Phase 8 | `backend/apps/ai_gateway`, `backend/apps/hiring`, `frontend/src/pages/HireConfidenceDecisionPage.tsx` | Report aggregation + WeasyPrint fallback PDF + RBAC tests | Implemented (Phase 8 Verified) |
| REQ-FEAT-10 | Sec 2, 7.2 | Live analytics dashboard: funnel, time-to-hire, cost-per-hire, sources, recruiter performance, exports | Phase 10 | `backend/apps/analytics`, `frontend/src/pages/AnalyticsPage.tsx` | SQL reconciliation tests + Excel/PDF export tests + Playwright E2E | Implemented (Phase 10 Verified) |

---

## 2. Technology, Architecture & Data Standards (Brief Section 3, 7.1, 10)

| ID | Brief Section | Requirement Summary | Target Phase | Implementation Area | Verification Strategy | Status |
|---|---|---|---|---|---|---|
| REQ-STACK-01 | Sec 3 | Frontend: React, HTML, CSS, Tailwind CSS only (no Bootstrap CSS), Bootstrap Icons, Axios, React Router, Recharts | Phase 0+ | `frontend/package.json`, `frontend/src/styles/tokens.css` | Dependency audit + Vite build + CSS check | Implemented (Verified Phases 0–10) |
| REQ-STACK-02 | Sec 3 | Backend: Python, Django, Django REST Framework, JWT auth, Celery + Redis | Phase 0+ | `backend/pyproject.toml`, `backend/config/` | `manage.py check`, pytest, Celery `--pool=solo` worker tests | Implemented (Verified Phases 0–10) |
| REQ-STACK-03 | Sec 3 | Database: Supabase PostgreSQL (dev) / Azure PostgreSQL B1MS (prod) with 5 least-privilege roles (`crm_app`, `crm_migrate`, `crm_report`, `crm_backup`, `crm_admin`) | Phase 0, 1, 3, 10 | `backend/config/settings/`, `infra/postgres/init-users.sql.example`, `apps/analytics/views_sql.py` | Migrated & `68/68` pytest + `crm_app`/`crm_report` 5-role isolation verified on live Docker PostgreSQL 16 (Phase 3); legacy `PyMySQL` rollback kept until Phase 4 | Implemented (Verified PostgreSQL 16 — Phase 3) |
| REQ-STACK-04 | Sec 3, 9 | Swagger/OpenAPI documentation defined before frontend integration | Phase 0+ | `drf-spectacular` (`/api/schema/`, `/api/docs/`) | `spectacular --validate` + Playwright Swagger check | Implemented (Verified Phases 0–10) |
| REQ-STACK-05 | Sec 3, 7.1 | Single shared AI service (`ai_gateway`); no direct Azure OpenAI calls in modules | Phase 0, 3+ | `backend/apps/ai_gateway` | Static import check + service unit tests | Implemented (Mock Adapter Mode; Verified Phases 3–10) |
| REQ-STACK-06 | Sec 3 | Multi-tenancy: `company_id` on every tenant-owned table; strict isolation across API/ORM/Celery/files/exports | Phase 0, 1+ | `backend/apps/tenants/`, `backend/apps/accounts/`, `backend/apps/rbac/`, all domain apps | Cross-tenant isolation & IDOR suite (Company A vs B) on MySQL 8 + Playwright | Implemented (Verified Phases 1–10) |
| REQ-STACK-07 | Sec 3 | Salary stored as annual INR CTC (integer/decimal rupees); Indian mobile numbers normalized to `+91` | Phase 2, 3, 9 | `apps/jobs/models.py`, `apps/candidates/models.py`, `apps/offers/models.py`, `apps/core/crypto.py` | Unit tests & MySQL 8 integration checks for annual INR CTC & `+91` encryption/HMAC | Implemented (Verified Phases 2–10) |
| REQ-STACK-08 | Sec 3 | Job portal integration (Naukri, LinkedIn, Indeed): MVP via XML/JSON job feeds & application-email ingestion | Phase 2 | `apps/jobs/views.py`, `apps/jobs/services.py` | JSON/XML feed tests & idempotent email-ingestion API tests | Implemented (Phase 2 Verified) |
| REQ-STACK-09 | Sec 3 | External integrations abstracted via `mock` / `sandbox` / `live` adapters (Azure OpenAI, Doc Intel, Speech, Blob, Graph, Google Cal, SMTP, MSG91, WhatsApp, Judge0, Teams/Meet) | Phase 0+ | `backend/apps/core/adapters.py` -> domain adapters | Adapter status endpoint (`/api/v1/system/status/`) & contract tests | Implemented (`mock`/`sandbox` locally; `live` gated on Phase 11 credentials) |
| REQ-STACK-10 | AGENTS Sec 14 | Mandatory blue-and-white light theme design system shared across Staff, Client, and Candidate portals | Phase 0+ | `frontend/src/styles/tokens.css`, `tailwind.config.ts` | Playwright computed-style & multi-viewport screenshot checks | Implemented (Verified Phases 0–10) |

---

## 3. Roles, Portals & Dynamic RBAC (Brief Section 4 & 4A)

| ID | Brief Section | Requirement Summary | Target Phase | Implementation Area | Verification Strategy | Status |
|---|---|---|---|---|---|---|
| REQ-RBAC-01 | Sec 4 | Roles supported: Admin, HR Manager, Recruiter, Interviewer, Management, Client, Candidate, Super Admin | Phase 1 | `backend/apps/accounts/`, `roles`, `user_roles` | Seeded role matrix & auth tests (MySQL 8) | Implemented (Verified) |
| REQ-RBAC-02 | Sec 4A | Dynamic DB-driven permissions (`roles`, `permissions`, `role_permissions`, `user_roles`) with scopes `all / team / own / assigned` | Phase 1 | `backend/apps/rbac/` | Admin live DB permission mutation tests | Implemented (Verified) |
| REQ-RBAC-03 | Sec 4A | Backend enforcement on every API, export, download, approve, override, delete; frontend hiding is never relied on | Phase 1+ | DRF permission classes (`HasDynamicRBACPermission`) + queryset scoping | Exhaustive negative RBAC & IDOR tests | Implemented (Phase 1 Verified) |
| REQ-RBAC-04 | Sec 4A | Interviewers see assigned candidates only; Clients see explicitly shared candidates only | Phase 1, 6, 8, 9 | Queryset filters & object permissions | Client portal boundary (Phase 1, 8, 9) & Interviewer assigned-only interviews/recordings (Phase 6) verified | Implemented (Phases 6, 8, 9 Verified) |
| REQ-RBAC-05 | Sec 4A | Separate email OTP login flows for Candidate and Client portals; blocked from all staff APIs and UI routes | Phase 1 | `backend/apps/accounts/`, `frontend/src/pages/` | Portal boundary E2E & token-scope 403 rejection tests | Implemented (Verified) |

---

## 4. End-to-End 17-Step Workflow & Status Machine (Brief Section 5)

| ID | Step / Stage | Requirement Summary | Module | Target Phase | Verification Strategy |
|---|---|---|---|---|---|
| REQ-WF-01 | Step 1 | Job create (skills, experience, qualification, salary, location, openings, rounds, pass marks), HR/client approval, publish to career page/portals/WhatsApp | M2 | Phase 2 | Job lifecycle & approval E2E |
| REQ-WF-02 | Step 2 | Application via career page, portal, feed/email, WhatsApp, referral, bulk CV upload; duplicate check by email & `+91` phone and profile linking | M2, M3 | Phase 2 | Duplicate detection & linking tests |
| REQ-WF-03 | Step 3 | AI chatbot collects education, experience, role, skills, projects, expected salary, notice period, availability, CV (EN/TA/HI) | Chatbot | Phase 4 | Multi-language chatbot completion E2E |
| REQ-WF-04 | Step 4 | AI parses CV (PDF/Word/scanned), builds profile, calculates evidence-based match % | M3 | Phase 3 | Parser & AI match unit/integration tests |
| REQ-WF-05 | Step 5 | Cutoff rules (60+ shortlist, 40-59 review, <40 not qualified), auto email/WhatsApp, recruiter override with written reason | M3, M1 | Phase 3 | Threshold, notification & override audit tests |
| REQ-WF-06 | Step 6 | Shortlisted candidate gets aptitude test invite link with validity period | M4 | Phase 5 | Invite dispatch & token expiry tests |
| REQ-WF-07 | Step 7 | Pre-test camera/mic/screen-share, ID photo check, rules & consent; AI proctoring violation capture | M4 | Phase 5 | Browser permission gate & violation tests |
| REQ-WF-08 | Step 8 | Aptitude report (score, accuracy, time, integrity score, clips); >50% + integrity cleared -> Round 1 | M4 | Phase 5 | Scoring, 3-strike freeze & recruiter review tests |
| REQ-WF-09 | Step 9 | Candidate picks slot; AI auto-books Round 1 with email/WhatsApp invites & reminders; Outlook/Google sync | M5 | Phase 6 | Slot booking, reschedule-once & no-show tests |
| REQ-WF-10 | Step 10 | AI Round 1 voice/video interview (8-12 Qs, 20-30m, follow-ups, recording with consent, transcript, scorecard) | M5 | Phase 6 | Weighted scorecard math & consent tests |
| REQ-WF-11 | Step 11 | Round 2 role-based assessment (coding, debugging, real-time, project task) via Monaco + Judge0 + plagiarism check | M6 | Phase 7 | Judge0 execution, test-case score & plagiarism tests |
| REQ-WF-12 | Step 12 | Agency jobs: recruiter shares shortlist to Client portal; client reviews, comments, approves/rejects | M7 | Phase 8 | Client sharing & approval E2E |
| REQ-WF-13 | Step 13 | HR interview (Teams/Meet link); HR reviews full history & Hire Confidence report; records feedback & Selected/Rejected/On hold | M7 | Phase 8 | Mandatory HR feedback/reason validation tests |
| REQ-WF-14 | Step 14 | Offer letter from template (designation, CTC breakup, joining date, terms), HR Manager approval, WeasyPrint PDF, delivery | M7 | Phase 9 | Approval gate & PDF generation tests |
| REQ-WF-15 | Step 15 | Candidate accepts via email OTP (time + IP recorded) or declines with reason; decline suggests next best candidate | M7 | Phase 9 | OTP verification, expiry & decline suggestion tests |
| REQ-WF-16 | Step 16 | Onboarding document checklist, upload, HR Verified/Rejected with reason, re-upload, joining reminders, Joined/Not joined | M7 | Phase 9 | Document verification & re-upload E2E |
| REQ-WF-17 | Step 17 | Real-time analytics/audit updates at every stage; reconciliation & exports | Dashboard | Phase 10 | Metric reconciliation & export tests |
| REQ-STATUS-01 | Sec 5 | Exact Candidate main & side statuses (`Applied`..`Joined`, `Not qualified`, `Rejected`, `On hold`, `Withdrawn`, `Offer declined`, `No-show`, `Under integrity review`) | M2–M7 | Phase 2–9 | State-transition validation tests |
| REQ-STATUS-02 | Sec 5 | Exact Job statuses (`Draft`, `Pending approval`, `Open`, `On hold`, `Closed`) | M2 | Phase 2 | Job state-machine unit tests |

---

## 5. Strict Business Rules (Brief Section 6.1 – 6.5)

| ID | Brief Section | Rule | Target Phase | Verification |
|---|---|---|---|---|
| REQ-SCR-01 | 6.1 | Match score weights: skills 40%, experience 25%, projects 15%, qualification 10%, other requirements 10% (editable per job) | Phase 3 | Weighted calculation & per-job override tests |
| REQ-SCR-02 | 6.1 | Cutoffs: `>=60%` Shortlisted, `40–59%` Recruiter review, `<40%` Not qualified | Phase 3 | Boundary tests (39.9, 40.0, 59.9, 60.0) |
| REQ-SCR-03 | 6.1 | Evidence required on every score (matched skills, missing skills, experience gap, CV lines) | Phase 3 | Schema validation rejecting reasonless scores |
| REQ-SCR-04 | 6.1 | Fake/copied CV detection (duplicate text similarity, impossible dates, overlapping jobs) | Phase 3 | Synthetic fake-CV fixture tests |
| REQ-SCR-05 | 6.1 | Blind mode hides name, photo, gender, age, college until shortlisted | Phase 3 | API serializer + UI redaction tests |
| REQ-SCR-06 | 6.1 | Recruiter/HR override requires written reason + immutable audit log | Phase 3 | Negative test (empty reason rejected) + audit assertion |
| REQ-APT-01 | 6.2 | Camera, microphone, full-screen share, ID photo face match, rules & recording consent mandatory before test start | Phase 5 | Playwright device/consent gating tests |
| REQ-APT-02 | 6.2 | Random selection by difficulty (easy/medium/hard), randomized order per candidate, test timer | Phase 5 | Randomization & timer expiry server enforcement |
| REQ-APT-03 | 6.2 | 9 tracked violation types (no face, >1 face, looking away >5s, talking/other voices, tab/window switch, exit fullscreen, screen share stopped, copy/paste, phone) | Phase 5 | Violation ingestion API & browser hook tests |
| REQ-APT-04 | 6.2 | 3-strike policy: Strike 1 warning, Strike 2 final warning, Strike 3 freeze for review (Admin configurable to terminate) | Phase 5 | State machine tests for freeze vs terminate |
| REQ-APT-05 | 6.2 | 10-second clip/screenshot + timestamp + type saved per violation | Phase 5 | Media upload & private blob retrieval tests |
| REQ-APT-06 | 6.2 | Integrity score = `100 - sum(violation_points)` displayed beside test score | Phase 5 | Score math unit tests |
| REQ-APT-07 | 6.2 | No candidate rejected solely for eye movement; recruiter marks Valid or Malpractice with reason | Phase 5 | Auto-reject guard test + review flow tests |
| REQ-APT-08 | 6.2 | Pass requires `>50%` score AND cleared integrity review | Phase 5 | Composite pass gate tests |
| REQ-INT-01 | 6.3 | Round 1 AI interview: 8–12 questions, 20–30 min, CV & job tailored + follow-ups on weak answers | Phase 6 | Prompt/session bounds & follow-up tests |
| REQ-INT-02 | 6.3 | Round 1 weights: technical 35%, problem solving 25%, practical 20%, communication 10%, confidence 10%; `>=60%` pass | Phase 6 | Weighted scorecard tests |
| REQ-INT-03 | 6.3 | Round 2 role-based (10 roles incl. Frontend/Backend/Full Stack/Python/Java/Data/AI-ML/Cloud/Testing/Other), `>=60%` pass, copy/paste & tab switch logged, plagiarism check | Phase 7 | Judge0 execution, telemetry & plagiarism tests |
| REQ-INT-04 | 6.3 | Recording only after explicit "I agree" click; transcript stored with recording | Phase 6 | Consent guard & withdrawal stop tests |
| REQ-INT-05 | 6.3 | Candidate reschedule allowed max once; no-show triggers reminder + 1 retry slot, then `No-show` | Phase 6 | Reschedule & Celery no-show job tests |
| REQ-INT-06 | 6.3 | HR interview requires feedback and reason before `Selected / Rejected / On hold` | Phase 8 | API validation rejecting missing reason |
| REQ-OFF-01 | 6.4 | Offer: template, designation, annual INR CTC breakup, joining date, location, probation, terms; HR Manager approval gate | Phase 9 | Non-HR-Manager approval 403 tests |
| REQ-OFF-02 | 6.4 | Offer validity 7 days default (editable), reminder day 5, auto-expire after day 7 | Phase 9 | Celery scheduled reminder/expiry tests |
| REQ-OFF-03 | 6.4 | Email OTP offer acceptance saving timestamp + client IP | Phase 9 | Hashed single-use OTP & IP logging tests |
| REQ-OFF-04 | 6.4 | 7 onboarding documents (ID, address, education, experience/relieving, payslips, bank, photo); HR Verified/Rejected with reason; re-upload; Joined/Not joined + next candidate suggestion | Phase 9 | Document upload/verify/re-upload E2E |
| REQ-PRIV-01 | 6.5 | DPDP Act 2023 explicit consent logs for data use, recording, proctoring | Phase 1, 2, 5, 6 | Consent ledger & audit tests |
| REQ-PRIV-02 | 6.5 | Recording retention default 90 days (editable); auto-delete media while keeping scores/reports | Phase 10 | Celery retention cleanup tests |
| REQ-PRIV-03 | 6.5 | Candidate self-service data export (download) & deletion request | Phase 10 | Export completeness & anonymization/deletion tests |
| REQ-PRIV-04 | 6.5 | Field-level encryption for phone, email, ID docs, bank details, salary; role-restricted decryption | Phase 1, 2, 9 | DB inspection (ciphertext) & unauthorized read tests |
| REQ-PRIV-05 | 6.5 | AI fairness: gender, religion, caste, age, photo, marital status stripped/prohibited from scoring prompts & payloads | Phase 3 | Fairness & adversarial prompt-injection tests |
| REQ-PRIV-06 | 6.5 | Audit log on every recording view, override, and decision with user & timestamp | Phase 1+ | Audit log creation assertions |

---

## 6. Final Acceptance Checklist (Brief Section 10 — 13 Release Gates)

| Gate ID | Brief Acceptance Test | Target Phase |
|---|---|---|
| REQ-DONE-01 | Job created -> approved -> published; applied via career page & WhatsApp; duplicate email/phone caught and linked | Phase 2, 4, 10 |
| REQ-DONE-02 | Chatbot collects all details + CV; AI gives match % + reasons; shortlist/rejection email sent automatically | Phase 3, 4, 10 |
| REQ-DONE-03 | Aptitude blocked without camera/mic/screen share; violations (tab switch, second face, leaving camera) saved with clips; 3rd violation freezes test | Phase 5, 10 |
| REQ-DONE-04 | Flagged test reviewed by recruiter before any rejection; >50% advances to Round 1 | Phase 5, 10 |
| REQ-DONE-05 | Round 1 auto-booked; AI asks CV-tailored questions, records with consent, produces Pass/Fail scorecard | Phase 6, 10 |
| REQ-DONE-06 | Round 2 code runs in browser via isolated Judge0, scored by test cases; copied solution flagged | Phase 7, 10 |
| REQ-DONE-07 | Client approves candidate in Client portal; HR sees full history + Hire Confidence report & selects with feedback | Phase 8, 10 |
| REQ-DONE-08 | Offer approved, sent, accepted via OTP; onboarding docs uploaded, verified, joining confirmed | Phase 9, 10 |
| REQ-DONE-09 | Every AI score shows reason + evidence; every override needs reason and appears in audit log | Phase 3, 10 |
| REQ-DONE-10 | Two test companies isolated; every role enforces exact access; candidates/clients blocked from staff screens | Phase 1, 10 |
| REQ-DONE-11 | Recordings auto-deleted after retention window; candidate can download and delete own data | Phase 10 |
| REQ-DONE-12 | Every dashboard metric reconciles against source tables; Excel and PDF exports work | Phase 10 |
| REQ-DONE-13 | Every page works cleanly at phone (`390x844`), tablet (`768x1024`), and desktop (`1440x900`) viewports | Phase 0–10 |

---

## 7. Phase 2 Verification Summary (M2 Jobs & Applications Vertical Slice)

- **Implemented & Verified (`Phase 2`):** `REQ-STACK-07` (`salary_min_inr` / `salary_max_inr`, `+91` phone normalization & HMAC deduplication), `REQ-STACK-08` (JSON/XML feeds + idempotent `EmailIngestionRecord` API), `REQ-WF-01` (Job CRUD, rounds/pass marks, HR/Client approvals, career/feed/WhatsApp publish flags, status history), `REQ-WF-02` (Career page, referral, bulk CV upload, duplicate email/+91 linking, private CV signed download, 409 same-job block), `REQ-STATUS-01` (All 15 main + 7 side candidate statuses defined; intake statuses `applied` / `profile_complete` / `on_hold` / `rejected` exercised in M2), `REQ-STATUS-02` (`draft`, `pending_approval`, `open`, `on_hold`, `closed_filled`, `closed_cancelled`), `REQ-PRIV-01` (mandatory DPDP consent on career apply), `REQ-PRIV-04` (Fernet phone ciphertext + masked display + signed CV retrieval), `REQ-DONE-01` (Job/career/duplicate gate; WhatsApp intake deferred to Phase 4), `REQ-DONE-13` (Desktop `1440x900`, Tablet `768x1024`, Phone `390x844` verified in Playwright).

## 8. Phase 3 Verification Summary (M3 Candidate Database & AI Resume Screening)

- **Implemented & Verified (`Phase 3`):**
  - `REQ-STACK-05`: `backend/apps/ai_gateway` (`AIEvaluation` model + `AIServiceGateway`) enforces a single shared AI service for embeddings (`embed_text`) and resume matching (`evaluate_resume_match`), tracking tokens, model version, adapter mode (`mock` / `live`), and estimated INR cost per `company_id`.
  - `REQ-FEAT-01`, `REQ-FEAT-02`, `REQ-FEAT-08`, `REQ-WF-04`, `REQ-WF-05`: Candidate skills (`candidate_skills`), talent pool (`talent_pool`), unified chronological timeline (`/candidates/{id}/timeline/`), `pdfplumber` / `python-docx` / `AzureDocIntelAdapter` (`mock`) CV parsing, automated shortlist/not-qualified email notifications, and server-side Blind Mode redaction until shortlisted.
  - `REQ-SCR-01` .. `REQ-SCR-06`, `REQ-PRIV-05`, `REQ-DONE-09`: Weighted scoring (`40/25/15/10/10` defaults, per-job editable), cutoff handling (`>=60` shortlisted, `40-59` recruiter review, `<40` not qualified), mandatory evidence lines, fake/copied CV + impossible date + overlapping job + prompt-injection flags, demographic fairness parity test, and mandatory written reason + immutable `AuditLog` on every override.

## 9. Phase 4 Verification Summary (Chatbot & Multi-Channel Messaging)

- **Implemented & Verified (`Phase 4`):**
  - `REQ-FEAT-06`, `REQ-WF-03`, `REQ-DONE-01` (WhatsApp channel), `REQ-DONE-02`: `backend/apps/chatbot` (`ChatbotSession`, `ChatbotMessage`, `WhatsAppWebhookEvent`), EN/TA/HI localization, 9-field conversational intake (`education`, `experience`, `role`, `skills`, `projects`, `expected_salary`, `notice_period`, `availability`, `cv`), mandatory DPDP consent check, Candidate + Application persistence + M3 screening score generation, privacy-safe `status_check`, `slot_booking` preference, `handoff` (`Notification` + `AuditLog`), and Shared AI Gateway FAQ deflection (`AIEvaluation` with `module="chatbot"`).
  - Signed Meta `GET`/`POST` WhatsApp webhook (`X-Hub-Signature-256` constant-time verification + `(company, external_message_id)` replay idempotency), staff Handoff & WhatsApp Dispatch console (`/app/chatbot`), redacted `MessageDispatchLog` UI, and `send_chatbot_followup_task` Celery cross-tenant `PermissionError` guard.
  - All Phase 0–4 pytest tests (`28 passed`), Vitest tests (`11 passed`), OpenAPI validation (`0` errors), and Playwright E2E tests (`10 passed` across Desktop `1440x900`, Tablet `768x1024`, Phone `390x844`) verified cleanly.

## 10. Phase 5 Verification Summary (M4 Aptitude Tests & Browser Proctoring)

- **Implemented & Verified (`Phase 5`):**
  - `REQ-FEAT-03`, `REQ-WF-06` .. `REQ-WF-08`, `REQ-APT-01` .. `REQ-APT-08`, `REQ-DONE-03`, `REQ-DONE-04`, `REQ-DONE-13`: Added `backend/apps/aptitude` (`question_bank`, `aptitude_tests`, `test_attempts`, `aptitude_answers`, `proctoring_violations`), private proctoring evidence storage with magic-byte validation and short-lived `TimestampSigner` retrieval (`proctoring.evidence_viewed` audited), and Celery invite reminder/expiry tasks (`aptitude.send_invite_reminder`, `aptitude.expire_overdue_attempts`).
  - Frontend deliverables: `/app/aptitude` (`AptitudeBuilderPage.tsx`), `/app/proctoring` (`ProctoringReviewPage.tsx`), `/candidate/aptitude/:attemptId` (`CandidateAptitudePage.tsx`), and Candidate Portal invite list (`CandidatePortalPage.tsx`).
  - All Phase 0–5 checks verified cleanly on live Docker MySQL 8 (`crm-mysql-1`, port `3307`) and live Redis (`redis-server`, port `6379`) with a running Celery worker (`--pool=solo`): `ruff` 0 errors, `makemigrations --check --dry-run` clean (`aptitude.0001_initial` applied to MySQL 8), `spectacular --validate` 0 errors, `TEST_USE_MYSQL=true pytest` (`30 passed`), `eslint .` 0 errors, Vitest (`13 passed`), `vite build` clean, and Playwright E2E (`11 passed` across Desktop/Tablet/Phone) with `/api/v1/system/status/` reporting `"status": "ready"`.

## 11. Phase 6 Verification Summary (M5 Scheduling & AI Round 1)

- **Implemented & Verified (`Phase 6`):**
  - `REQ-FEAT-04`, `REQ-WF-09`, `REQ-WF-10`, `REQ-INT-01`, `REQ-INT-02`, `REQ-INT-04`, `REQ-INT-05`, `REQ-RBAC-04`, `REQ-PRIV-01`, `REQ-PRIV-06`, `REQ-DONE-05`, `REQ-DONE-13`: Added `backend/apps/interviews` (`interviewer_availability`, `interviews`, `interview_recordings`, `interview_transcripts`, `interview_scorecards`), calendar sync & speech adapter wrappers (`MicrosoftGraphAdapter`, `GoogleCalendarAdapter`, `AzureSpeechAdapter` in honest `mock` mode), private recording magic-byte storage + signed links (`interview.recording_viewed` audited), and Celery tasks (`interviews.send_reminder`, `interviews.check_no_shows`).
  - Extended `AIServiceGateway` (`apps.ai_gateway`) for scrubbed CV+job 8–12 question generation, weak-answer adaptive follow-ups, and exact `35/25/20/10/10` weighted Round 1 scoring (`>= 60%` -> `ApplicationStatus.ROUND_1_PASSED`), plus Round 1 timeline events in `CandidateTimelineView`.
  - Frontend deliverables: `/app/interviews` (`InterviewsPage.tsx`), `/app/interviews/:interviewId` (`InterviewDetailPage.tsx`), `/candidate/interviews/:interviewId` (`CandidateInterviewPage.tsx`), and Candidate Portal booking list (`CandidatePortalPage.tsx`).
  - Verified against live Docker MySQL 8 (`crm-mysql-1`, `3307`), live Redis (`redis-server`, `6379`), and running Celery worker (`--pool=solo`) with automated backend tests, frontend lint/Vitest/build, OpenAPI validation, and Playwright E2E across Desktop, Tablet, and Phone.
- **Implemented & Verified (`Phase 7`):**
  - `REQ-FEAT-05`, `REQ-WF-11`, `REQ-INT-01`, `REQ-INT-03`, `REQ-RBAC-04`, `REQ-PRIV-06`, `REQ-DONE-06`, `REQ-DONE-13`: Added `backend/apps/assessments` (`assessments`, `coding_problems`, `test_cases`, `assessment_attempts`, `submissions`, `execution_results`, `plagiarism_findings`), strict non-host Judge0 isolation adapter (`apps/assessments/judge0.py` supporting `live`/`sandbox` REST over validated SSRF-guarded URLs plus non-executing AST/rubric `mock` mode with `builtins.exec`/`eval`/`subprocess`/`os.system` traps verified), intra-tenant structural/token plagiarism engine (`apps/assessments/plagiarism.py`), and Celery tasks (`assessments.send_round2_invite`, `assessments.process_plagiarism_audit`).
  - Extended `AIServiceGateway.evaluate_round2_assessment` (`apps.ai_gateway`) for weighted `>= 60%` grading (`ApplicationStatus.ROUND_2_PASSED`) and practical project rubric evaluation, plus Round 2 timeline events in `CandidateTimelineView`.
  - Frontend deliverables: local bundled Monaco Editor component (`CodeEditorPane.tsx`), `/app/round2` (`Round2LibraryPage.tsx` across all 10 role tracks), `/app/round2/:attemptId` (`Round2ReportPage.tsx`), `/candidate/assessments/:attemptId` (`CandidateAssessmentPage.tsx`), and Candidate Portal Round 2 task list (`CandidatePortalPage.tsx`).
  - Verified across live MySQL 8, Redis, Celery (`--pool=solo`), `ruff`, Django checks, OpenAPI validation, Vitest + Vite production build, and Playwright E2E (Desktop, Tablet, Phone).

## 12. Phase 8 Verification Summary (M7 Client Portal, Candidate Sharing, Hire Confidence & HR Decision)

- **Implemented (`Phase 8`):**
  - `REQ-FEAT-07`, `REQ-WF-12`, `REQ-WF-13`, `REQ-INT-06`, `REQ-PRIV-06`, `REQ-DONE-07`, `REQ-DONE-13`: Added `backend/apps/hiring` (`clients`, `client_users`, `client_job_requests`, `shared_candidates`, `client_feedback`, `hire_confidence_reports`, `hr_interviews`, `hr_feedback`), strict `IsClientPortalUser` shortlist isolation (`404` on unshared/cross-company IDs), `allow_recording_access` gating (`default=False`, `403` + `client.recording_access_denied` audit when denied, `client.recording_viewed` when allowed), Teams/Google Meet `HRInterview` scheduling via `MicrosoftGraphAdapter` & `GoogleCalendarAdapter` (`mock` mode), and Celery notification tasks (`hiring.notify_client_share`, `hiring.notify_hr_interview` with cross-tenant `PermissionError` guards).
  - Extended `AIServiceGateway.generate_hire_confidence_report` (`apps.ai_gateway`, `module="hr_decision"`) aggregating Screening, Aptitude, Integrity, AI Round 1, Round 2 Practical, and Client review scores into weighted `0–100%` confidence scores, strengths, and risks/gaps with protected attributes stripped; extended `CandidateTimelineView` with client-share, confidence-report, HR-interview, and HR-decision events.
  - Enforced dynamic RBAC permission `interviews.approve` (`HR Manager` only by default; `Recruiter`/`Admin`/`Interviewer`/`Management`/`Client` receive `403`) plus mandatory non-blank `feedback_notes` and `decision_reason` before transitioning any application to `Selected`, `Rejected`, or `On hold`.
  - Frontend deliverables: enhanced `/client` (`ClientPortalPage.tsx` with job requests, agency job approvals, shared candidates dossier, recording gate, and comments/shortlist/approve/reject), `/app/hr-interviews` (`HrInterviewsPage.tsx`), `/app/hr-interviews/:applicationId` (`HireConfidenceDecisionPage.tsx` with Recharts cross-round comparison bar chart and mandatory HR Manager selection form), plus sidebar/route wiring in `StaffLayout.tsx` and `App.tsx`.
  - Verification executed after final edits across live MySQL 8, Redis, Celery (`--pool=solo`), `ruff`, OpenAPI validation, Vitest + Vite production build, and Playwright E2E (Desktop `1440x900`, Tablet `768x1024`, Phone `390x844`).

## 13. Phase 9 Verification Summary (M7 Offers, Email OTP Acceptance & 7-Document Onboarding)

- **Implemented & Verified (`Phase 9`):**
  - `REQ-STACK-07`, `REQ-FEAT-01`, `REQ-WF-14` .. `REQ-WF-16`, `REQ-STATUS-01`, `REQ-OFF-01` .. `REQ-OFF-04`, `REQ-PRIV-04`, `REQ-DONE-08`, `REQ-DONE-13`: Added `backend/apps/offers` (`offer_templates`, `offers`, `offer_otp_challenges`, `onboarding_documents`, `onboarding_records`) with `offers.0001_initial` applied cleanly to MySQL 8.
  - Offer workflow: reusable HTML/text offer templates (seeded default per company in `seed_synthetic_data`), encrypted annual INR CTC breakup (`ctc_breakup_encrypted` + equality check against `annual_ctc_inr`), pre-approval edit gate (`offers.update`), mandatory `HR Manager` (`offers.approve`) approval & send gate (`403` for Recruiter/Management/Interviewer, `400` sending draft before approval), WeasyPrint `70.0` PDF generation (reporting `weasyprint_pdf` `configured_mode="live"`, `effective_mode="mock"` cleanly via `%PDF-1.4` fallback on Windows lacking `libgobject-2.0-0`), and short-lived `TimestampSigner` PDF download links (`offer.pdf_downloaded` audited).
  - Validity & OTP acceptance/decline: editable `validity_days` defaulting to `7` (`CompanySettings.offer_validity_days`), idempotent Celery Day-5 validity reminders & post-Day-7 auto-expiry (`offers.process_reminders_and_expiry`), hashed single-use 6-digit email OTP (`OfferOTPChallenge`, plaintext never logged in notifications/audit), capture of `accepted_at` + `accepted_ip`, automatic provisioning of all 7 onboarding document types (`id_proof`, `address_proof`, `education_certificate`, `experience_relieving`, `last_payslips`, `bank_details`, `photo`) + `OnboardingRecord` on accept, mandatory written `decline_reason` on decline (`Offer declined`), and ranked `suggest_next_best_candidates` recommendations.
  - Onboarding & Client Portal: magic-byte upload validation (`.pdf`, `.png`, `.jpg`, `.jpeg`), encrypted `sensitive_metadata_encrypted` + `masked_reference` (`************6789`), HR document verification or rejection requiring written reason (`onboarding.update`), candidate re-upload (`reupload_count`), Celery joining reminders (`offers.send_joining_reminders`), `HR Manager`-only joining confirmation (`onboarding.approve` -> `Joined` / `Not joined` + replacement suggestion), `CandidateTimelineView` events for offer/onboarding transitions, and read-only Client Portal offer/joining view (`/api/v1/client/offers/`) omitting CTC breakup/IP/KYC.
  - Frontend deliverables: `/app/offers` (`OffersPage.tsx`), `/app/onboarding` (`OnboardingPage.tsx`), `/candidate/offers` (`CandidateOfferPage.tsx`), XSS-safe React `OfferLetterPreview.tsx`, updated `CandidatePortalPage.tsx` (offers/onboarding launcher card), updated `ClientPortalPage.tsx` (`Agency Offers & Joining Updates` card), `Draft Offer Letter` link in `HireConfidenceDecisionPage.tsx`, and route/nav wiring in `StaffLayout.tsx`, `PortalGuards.tsx`, and `App.tsx`.
  - Verification results (executed against live Docker MySQL 8 `crm-mysql-1` on `3307`, native MySQL 8 `127.0.0.1:3306`, live Redis `6379`, and Celery `--pool=solo` with `JUDGE0_MODE=mock` and `weasyprint_pdf` fallback `mock`): `ruff check .` `0` errors, `makemigrations --check --dry-run` no changes, `manage.py check` `0` issues, `spectacular --validate` `0` errors, `pytest` `46 passed` (Phases 0–9 incl. `4` Phase 9 tests), `eslint` `0` errors, `tsc -b` `0` errors, Vitest `10` files / `22 passed` (incl. `3` Phase 9 tests), `vite build` succeeded (`2m 4s`), and Playwright E2E `15 passed` (`7.2m`, Phases 0–9 incl. Phase 9 across Desktop `1440x900`, Tablet `768x1024`, Phone `390x844`).

## 14. Phase 10 Verification Summary (Dashboards, Reconciliation, Exports & DPDP Privacy Governance)

- **Implemented & Verified (`Phase 10`):**
  - `REQ-FEAT-10`, `REQ-WF-17`, `REQ-STACK-03`, `REQ-PRIV-02`, `REQ-PRIV-03`, `REQ-DONE-01` .. `REQ-DONE-13`: Added `backend/apps/analytics` (`RecruitmentCost` / `CostCategory`, anonymized MySQL reporting views `v_report_job_funnel`, `v_report_source_quality`, `v_report_recruiter_performance` in `views_sql.py` with `OperationalError(1142)` guard, `compute_analytics_dashboard` with `date_from`/`date_to`/`job_id`/`recruiter_id`/`client_id`/`source_code` filters, `reconcile_analytics_with_sql`, `openpyxl==3.1.5` `.xlsx` export, shared `apps.core.pdf` `.pdf` export, and idempotent Celery `analytics.send_daily_management_summary` task) and `backend/apps/privacy` (`RetentionRunLog`, `CandidateDeletionRequest`, Celery `privacy.purge_expired_recordings` task defaulting to `90` days while preserving scores/scorecards/transcripts, `404` purged-recording guard in `apps.interviews.views`, Candidate self-service DPDP JSON export, and confirmed anonymization/erasure with SHA-256 hash retention).
  - Enforced strict role & portal boundaries: `Management` holds `dashboards.read` + `dashboards.export` (`all`, read-only — `403` on cost/digest writes), `Recruiter` scoped to `own`, `Interviewer` scoped to `assigned`, and `Client` scoped strictly to agency requisitions via `GET /api/v1/client/analytics/`. Resolved Question `Q-002` in `docs/DECISIONS.md` (`ADR-016`).
  - Frontend deliverables: Magic UI `NumberTicker` (`components/magicui/number-ticker.tsx`), `/app/analytics` (`AnalyticsPage.tsx` with Recharts Hiring Funnel & Round Average Score charts, filters, SQL Reconciliation panel, `.xlsx`/`.pdf` exports, Cost-per-Hire expense ledger, Daily Management digest), `/app/privacy` (`PrivacyGovernancePage.tsx` with retention schedule & anonymized erasure ledger), `StaffOverviewPage.tsx` live KPI cards, `ClientPortalPage.tsx` `Agency Hiring Analytics` summary, `CandidatePortalPage.tsx` DPDP JSON export & confirmed erasure workflow (`logout({ skipRemote: true })`), plus `StaffLayout.tsx` & `App.tsx` wiring.
  - Verification results (executed against live Docker MySQL 8 `crm-mysql-1` on `3307`, native MySQL 8 `127.0.0.1:3306`, live Redis `6379`, and Celery `--pool=solo` with `JUDGE0_MODE=mock`, `weasyprint_pdf` fallback `mock`, and Azure/messaging adapters in `mock` mode):
    - Backend (`task-4311`, zero backend changes afterward): `ruff check .` (`All checks passed!`), `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0` issues), `spectacular --validate` (`0` errors, `12` naming warnings), `pytest --reuse-db -v` on MySQL `3307` **`50 passed`** in `320.17s` (Phases 0–10 incl. `4` Phase 10 tests in `test_phase10_analytics_privacy.py`).
    - Frontend (`task-4430` & `task-4434`, post-final edit): `eslint .` (`0` errors), `tsc -b` (`0` errors), Vitest **`11` files / `26 passed`** in `63.65s` (incl. `4` Phase 10 tests in `Phase10AnalyticsPrivacy.test.tsx`), `vite build` (`✓ 2247 modules transformed`, built in `2m 13s`).
    - Playwright E2E (`task-4395`, live Django + Celery `--pool=solo` + Vite): **`16 passed`** in `7.5m` (Phases 0–10 incl. `phase10-analytics-privacy.spec.ts` across Desktop `1440x900`, Tablet `768x1024`, Phone `390x844` with zero horizontal overflow, zero `pageerror`s, and zero unexpected console errors).
  - Release Readiness Note (`REQ-DONE-01` .. `REQ-DONE-13`): All 13 core platform acceptance journeys are implemented and verified end-to-end against real MySQL 8, Redis, Celery, and Chromium; external paid/cloud services (`Azure OpenAI`, `Document Intelligence`, `Speech`, `Blob Storage`, `Graph/Google Calendar`, `MSG91`, `WhatsApp Cloud API`, `Judge0` standalone cluster, native Linux `WeasyPrint` libs) remain in explicitly labelled `mock` adapter mode until Phase 11 staging provisioning & credentials.

## 15. Phase 11 Verification Summary (Azure Staging & Demo/Release Readiness)

- **Implemented & Verified (`Phase 11`):**
  - **Staging/Prod Settings & Beat Automation:** Hardened `backend/config/settings/staging.py`, added `backend/config/settings/prod.py`, and configured `CELERY_BEAT_SCHEDULE` (`base.py`) with 6 registered tenant-safe periodic tasks (`aptitude.expire_overdue_attempts`, `interviews.check_no_shows`, `offers.process_reminders_and_expiry`, `offers.send_joining_reminders`, `analytics.send_daily_management_summary`, `privacy.purge_expired_recordings`).
  - **Containers, Azure IaC, CI & Runbook:** Added `backend/Dockerfile` (WeasyPrint Pango/GTK runtime + `gunicorn` + healthcheck), `frontend/Dockerfile` + `frontend/nginx/default.conf`, `infra/azure/staging.bicep` + `staging.parameters.example.json` (Azure Container Apps, internal-only `judge0`, Key Vault RBAC, Private Blob, MySQL 8, Redis, App Insights), manual `workflow_dispatch` CI gate `.github/workflows/deploy-staging.yml` (`environment: staging`), `infra/scripts/backup-restore-drill.ps1` / `.sh`, and `docs/RUNBOOK-STAGING-ROLLBACK.md`.
  - **Readiness & Marketplace Inspection:** Added `backend/apps/core/readiness.py`, `verify_staging_readiness` management command, `GET /api/v1/system/deployment-readiness/` (`Admin` / `Super Admin`), `GET /api/v1/superadmin/marketplace-events/` (`Super Admin` only, honest `mock` status until partner credentials arrive), and Frontend `/app/release-readiness` (`ReleaseReadinessPage.tsx`) wired in `StaffLayout.tsx` & `App.tsx`.
  - **Verification Results:**
    - **Backup & Restore Drill (`backup-restore-drill.ps1` vs live Docker MySQL 8 `crm-mysql-1`):** Created `192,854`-byte SQL dump (`SHA256=D16C2E1D47CD6C0B9E8BAD571D29518CF01F441E87D1E31A2BDBC95875A31108`), restored into isolated `crm_backup_drill_tmp`, verified `79/79` table parity, and dropped scratch schema cleanly.
    - **Backend (`task-4646`):** `verify_staging_readiness` (`PendingMigrations=0`, `BeatTasks=6`, `Artifacts=8/8`), `ruff check .` (`All checks passed!`), `makemigrations --check --dry-run` (`No changes detected`), `manage.py check` (`0` issues), `spectacular --validate` (`0` errors), and `pytest --reuse-db -v` on MySQL `3307` **`54 passed` in `699.98s`** (Phases 0–11 incl. `4` Phase 11 tests in `test_phase11_staging_readiness.py`).
    - **Frontend (`task-4595` & `task-4599`):** `eslint .` (`0` errors), `tsc -b` (`0` errors), Vitest **`12` files / `28 passed` in `118.22s`** (incl. `2` Phase 11 tests in `Phase11Readiness.test.tsx`), `vite build` (`✓ 2248 modules transformed`, `2m 10s`).
    - **Playwright E2E (`task-4629`, live Django + Celery `--pool=solo` + Vite):** **`17 passed` in `13.1m`** (Phases 0–11 incl. `phase11-staging-readiness.spec.ts` across Desktop `1440x900`, Tablet `768x1024`, Phone `390x844` with zero horizontal overflow and zero unexpected console/page errors).
  - **Cloud Deployment Gate:** Live Azure resource provisioning, container registry pushes, and Microsoft Marketplace activation (`MARKETPLACE_MODE=live`) remain explicitly gated on user deployment authorization and partner credentials (`AGENTS.md §4.3`).

## 16. Migration Phase 1 & Phase 2 Verification Summary (Security Audit Remediation & Password/Passkey/TOTP Auth)

- **Migration Phase 1 (Security Audit Remediation — Branch `migration/phase-1-security-audit-remediation` @ `326f643`):**
  - Resolved `PR1-001` (fail-closed `WHATSAPP_APP_SECRET` validation), `PR1-002` (`TalentPoolEntry` intake without auto-applying to newest job), `PR1-003` (authenticated Candidate Portal identity required before `status_check`), `PR1-004` (`Candidate.email_encrypted` + tenant-scoped `email_hmac` blind index + `candidates.0004` migration + `collected_data_json` redaction), plus `CRM-002`, `CRM-005` (DNS/IP SSRF blocking in `judge0.py`), and `CRM-009` (`TRUSTED_PROXY_IPS` parsing).
- **Migration Phase 2 (Zero-OTP Password/Passkey/TOTP Auth — Branch `migration/phase-2-passkey-auth`):**
  - Removed `EmailOTPChallenge`, `OfferOTPChallenge`, `/auth/*/otp/*`, `/candidate/offers/*/otp/*`, `EmailSMTPAdapter`, `MSG91Adapter`, and `sms` channel (`accounts.0003`, `offers.0002`, `tenants.0002`).
  - Configured `Argon2PasswordHasher` & `BCryptSHA256PasswordHasher`, `webauthn==2.8.0` (`py_webauthn`), `@simplewebauthn/browser==14.0.0`, `pyotp==2.12.2`, `qrcode==8.2`, `PasskeyCredential`, `SetupCodeChallenge` (24-hour direct handover + QR SVG, never emailed/SMS/WhatsApp'd), `WebAuthnChallenge`, and `BrevoEmailAdapter` with `_assert_no_prohibited_secrets` rejecting OTPs/setup codes/passwords.
  - Added Staff/Client/Candidate Password + Passkey + TOTP flows, Candidate Career/Portal registration with optional Career Page password + DPDP consent, Recruiter/Admin direct 24h setup code provisioning (`POST /api/v1/users/`, `POST /api/v1/users/<id>/setup-code/`, `POST /api/v1/hiring/clients/<id>/users/`), and Passkey Offer Confirmation (`POST /api/v1/candidate/offers/<id>/passkey/options/`, saving `accepted_at`, `accepted_device`, `accepted_ip`, `accepted_passkey_id`).
  - Frontend deliverables: `SecurityEnrollmentCard.tsx`, `SetupHandoffCard.tsx`, updated `api.ts` & `auth.tsx`, refactored `StaffLoginPage.tsx`, `ClientLoginPage.tsx`, `CandidateLoginPage.tsx`, `UsersPage.tsx`, `CandidateOfferPage.tsx`, `CandidatePortalPage.tsx`, `ClientPortalPage.tsx`, `SettingsPage.tsx`, `TemplatesPage.tsx`, `OnboardingPage.tsx`, `PortalHubPage.tsx`, `SystemReadinessPage.tsx`, `CareerJobDetailPage.tsx`, and updated Vitest & Playwright E2E specs (virtual WebAuthn authenticator + 24h setup codes).
  - **Mitigated Audit `CRM-008`:** Verified `ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True`, logout token revocation, and documented threat model (`ADR-021`, `docs/SECURITY.md`).
  - **Verified Results (after final code edits):** `ruff check .` (`0` errors), `manage.py check` (`0` issues), `makemigrations --settings=config.settings.test --check --dry-run` (`No changes detected`), `spectacular --settings=config.settings.test --validate` (`Errors: 0`), **`pytest` `64 passed` (`0` failed)**, `tsc -b` (`0` errors), `eslint .` (`0` errors), `vite build` (`✓ 2270 modules transformed`, `0` errors), Vitest **`13` files / `33 passed` (`0` failed)**, and live Chromium Playwright E2E with WebAuthn virtual authenticator (`phase1-auth-tenancy.spec.ts` `2/2` passed; `phase9-offers-onboarding.spec.ts` `1/1` passed; `phase2`, `phase5`–`phase8`, `phase10` E2E specs migrated off OTP with zero OTP references remaining).

## 17. Migration Phase 3 Verification Summary (Supabase & Azure PostgreSQL Migration)

- **Migration Phase 3 (Supabase / Azure PostgreSQL Migration — Branch `migration/phase-3-postgres-supabase`):**
  - Added `psycopg[binary]>=3.2,<4.0` (`psycopg 3.3.9` installed in `backend/.venv`), made `PyMySQL` optional in `backend/manage.py` & `backend/config/__init__.py` for Phase 3 rollback compatibility only, and added stdlib `parse_database_url()` + `build_database_config()` in `backend/config/settings/base.py` supporting Supabase Transaction Pooler (`port 6543` / `pgbouncer=true` -> `CONN_MAX_AGE=0`, `DISABLE_SERVER_SIDE_CURSORS=True`), remote `sslmode=require` defaults, and Azure `DB_SSL_CA` (`sslrootcert`).
  - Updated `backend/config/settings/staging.py` (mandating `django.db.backends.postgresql`, rejecting SQLite & legacy MySQL, configuring `sslmode` & `sslrootcert`), `backend/config/settings/test.py` (`TEST_USE_POSTGRES=true` precedence), `backend/config/settings/local.py`, `.env.example`, and `.github/workflows/ci.yml` (`postgres:16` service with `TEST_USE_POSTGRES: "true"`).
  - Ported `backend/apps/analytics/views_sql.py` (`create_reporting_views` / `drop_reporting_views` handling PostgreSQL `pgcode == "42501"` & MySQL `1142` while preserving `0001_initial.py` symbol aliases), `apps/analytics/services.py` (`company.id` UUID param + PostgreSQL `information_schema.views` reconciliation), and `apps/core/views.py` / `serializers.py` / `readiness.py` / `verify_staging_readiness.py` + `frontend/src/lib/api.ts`, `SystemReadinessPage.tsx`, and `ReleaseReadinessPage.tsx`.
  - Fixed PostgreSQL-enforced `NotSupportedError: FOR UPDATE cannot be applied to the nullable side of an outer join` in `backend/apps/accounts/services.py` (`complete_passkey_authentication` removing nullable `.select_related("user", "company")` on `.select_for_update()`) after auditing every `select_for_update()` call site across all 15 apps.
  - Added `infra/postgres/init-users.sql.example` implementing the 5 least-privilege roles (`crm_migrate`, `crm_app`, `crm_report`, `crm_backup`, `crm_admin`) and `backend/tests/test_phase3_postgres_parity.py`.
  - Verified zero Supabase Auth, Storage, Edge Functions, `auth.uid()` RLS, or frontend-to-Supabase calls across the codebase.
  - **Verified Results (after final code edits):**
    - **Live Docker PostgreSQL 16 (`crm-pg16-test`, port `5433`):** Full `manage.py migrate` across all 15 domain apps + core apps applied cleanly; `seed_synthetic_data` (`2` synthetic companies) succeeded; `verify_staging_readiness` passed `7/7` readiness checks (`DB=postgresql`, `PendingMigrations=0`, `Views=3`, `Artifacts=9/9`); `infra/postgres/init-users.sql.example` role test confirmed `crm_report` reads all `3` `v_report_*` views while blocked (`pgcode=42501`) on `candidates`, `users`, `offers`, and `onboarding_documents`, and `crm_app` reads `jobs` while blocked (`pgcode=42501`) on `CREATE TABLE`; `ruff check .` (`All checks passed!`), `manage.py check` (`0` issues), `manage.py makemigrations --check --dry-run` (`No changes detected`), `manage.py spectacular --validate` (`0` errors), and **`pytest -v` (`TEST_USE_POSTGRES=true`) `68 passed, 0 failed` in `363.90s`**.
    - **Offline & Frontend Regression Checks:** Offline SQLite `pytest -q` **`68 passed, 0 failed`**; `npm run lint` (`0` errors, `1` pre-existing warning in `auth.tsx`), `npx tsc -b` (`0` errors), Vitest **`13` files / `33 passed` (`0` failed)**, and `vite build` (`✓ 2270 modules transformed`, `0` errors).
