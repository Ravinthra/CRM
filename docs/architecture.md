# System Architecture — Recruitment & Staffing CRM

**Last Updated:** 2026-12-03 (Phase 7 — Azure PostgreSQL B1MS, 8 GB Linux VM & Hardened CI/CD)  
**Target Stack (27 Nov 2026 Brief):** React + TypeScript + Tailwind CSS (no Bootstrap CSS) | Python + Django + DRF + SimpleJWT + `py_webauthn` + `pyotp` | Supabase PostgreSQL (dev) / Azure PostgreSQL Flexible Server B1MS (prod) | Protected `/jobs/...` + `pg_cron`/`pg_net` (dev) / Azure cron (prod) | Gemini & Cloudinary (dev) -> Azure OpenAI, Azure Speech & Azure Blob (prod) | Apache Superset (read-only `crm_report`) | Brevo (links-only email) | Judge0 + Monaco

> **Migration Status (Phase 7):** Protected `/jobs/*` endpoints, `ai_service`, `file_service`, local + Azure production Compose stacks (`backend`, `frontend`, `judge0`, `superset`), 10 anonymized `v_report_*` PostgreSQL views, strictly read-only `crm_report` role enforcement, SQL Lab disabled for analysts, server-locked Superset guest-token embedding, inbound-first WhatsApp policy, and Azure PostgreSQL B1MS + 8 GB Linux VM IaC ([staging.bicep](file:///d:/Rv/IQ/CRM/infra/azure/staging.bicep), [docker-compose.prod.yml](file:///d:/Rv/IQ/CRM/infra/azure/docker-compose.prod.yml), [DEPLOYMENT-AZURE.md](file:///d:/Rv/IQ/CRM/docs/DEPLOYMENT-AZURE.md)) are verified (`78/78` backend pytest on SQLite & PostgreSQL 16; real PG16 `backup-restore-drill.ps1`; `33/33` Vitest; `vite build`; `phase11-staging-readiness.spec.ts`). Live Azure provisioning remains gated on operator approval & quota confirmation.

---

## 1. Repository & Monorepo Layout

```text
CRM/
├── AGENTS.md                       # Persistent engineering, design, and phase-gate rules
├── ANTIGRAVITY_MASTER_PROMPT.md    # Master execution prompt
├── README.md                       # Local developer setup, test, lint, and docker instructions
├── docker-compose.yml              # Local/dev Backend, Judge0 sandbox, Superset BI, and Vite Frontend orchestration
├── .env.example                    # Placeholder-only environment configuration template
├── .gitignore
├── .github/workflows/ci.yml        # Automated CI lint, typecheck, PostgreSQL 16 backend tests, unit tests & build
├── .github/workflows/deploy-staging.yml # Manual approval-gated staging container build & deploy workflow
├── docs/
│   ├── architecture.md
│   ├── DECISIONS.md
│   ├── PROVIDER_SWITCHING.md
│   ├── SUPERSET_ANALYTICS.md
│   ├── requirements-traceability.md
│   ├── roadmap.md
│   ├── RUNBOOK-STAGING-ROLLBACK.md
│   └── SECURITY.md
├── infra/
│   ├── azure/
│   │   ├── staging.bicep           # Azure PostgreSQL B1MS (32 GB) + 8 GB Linux VM + Key Vault + Blob IaC
│   │   ├── staging.parameters.example.json
│   │   ├── docker-compose.prod.yml # Production Linux host Compose (React/Nginx, Django, Judge0, Superset)
│   │   └── nginx.prod.conf         # Edge reverse proxy locking public /jobs/* -> 403
│   ├── postgres/
│   │   ├── init-users.sql.example  # Least-privilege PostgreSQL 16 roles (crm_app, crm_migrate, crm_report, crm_backup, crm_admin)
│   │   └── pg_cron-jobs.sql.example # Supabase pg_cron + pg_net 1-minute scheduler for /jobs/*
│   ├── superset/
│   │   ├── superset_config.py      # Apache Superset SimpleCache 300s, Embedded SDK, no-Redis config
│   │   └── bootstrap_superset.py   # Read-only crm_report dataset setup & SQL Lab stripping
│   └── scripts/
│       ├── backup-restore-drill.ps1
│       ├── backup-restore-drill.sh
│       └── run-scheduled-jobs.sh   # Production Linux/Azure cron invocation script for /jobs/*
├── backend/
│   ├── Dockerfile                  # Non-root Gunicorn + WeasyPrint GTK/Pango runtime image
│   ├── manage.py
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── config/
│   │   ├── urls.py
│   │   ├── wsgi.py
│   │   ├── asgi.py
│   │   └── settings/
│   │       ├── base.py
│   │       ├── local.py
│   │       ├── test.py
│   │       ├── staging.py
│   │       └── prod.py
│   ├── apps/
│   │   └── core/                   # Phase 0 foundation: health, abstract base models, adapter registry, AI gateway stub, synthetic seed framework
│   └── tests/
└── frontend/
    ├── package.json
    ├── tsconfig.json
    ├── vite.config.ts
    ├── tailwind.config.ts
    ├── components.json             # shadcn/ui configuration
    ├── playwright.config.ts
    ├── e2e/                        # Durable Playwright browser suites
    └── src/
        ├── styles/tokens.css       # Shared Blue & White CSS variables
        ├── lib/                    # Axios API client, cn() utility
        ├── components/             # Shared UI primitives (shadcn, Magic UI, Motion wrapper)
        └── pages/                  # Portal shells & Phase 0 System Readiness console
```

---

## 2. Logical Architecture & Portal Boundaries

The application serves **three isolated user planes** over one REST/OpenAPI backend:

1. **Staff Workspace (`/app/*` -> future Phases 1–10):**
   - Roles: `Admin`, `HR Manager`, `Recruiter`, `Interviewer`, `Management`, plus `Super Admin` support role.
   - Authentication: Staff JWT (`djangorestframework-simplejwt`) with short-lived access tokens and rotated refresh tokens.
2. **Client Portal (`/client/*` -> Phase 1 & Phase 8):**
   - Role: `Client` (agency clients).
   - Authentication: Recruiter-issued 24-hour direct setup code (`qrcode` SVG) to Password + Passkey / `pyotp` session (`portal_scope = "client"`), barred from staff routes and unshared candidates.
3. **Candidate Portal & Career Site (`/careers/*`, `/candidate/*` -> Phase 1, 2, 4, 5, 6, 7, 9, 10):**
   - Role: `Candidate`.
   - Authentication: Public career browsing + Email/Password registration & Passkey login (`portal_scope = "candidate"`) for personal profile, chatbot history, tests, interviews, Passkey-confirmed offers, and onboarding documents. Zero OTPs.

**API-First Contract Rule:** Every endpoint is registered in OpenAPI 3 via `drf-spectacular` (`/api/schema/`, `/api/docs/`, `/api/redoc/`) with request/response serializers, permission requirements, and error shapes before frontend integration.

---

## 3. Multi-Tenancy & Data Isolation Strategy

- **Tenant Key:** Every tenant-owned database table includes an explicit `company_id` foreign key (not nullable, indexed) or a strict enforceable parent-child relationship to a `company_id`-owned record.
- **Base Abstract Models (`apps/core/models.py`):**
  - `TimeStampedModel` (`id` UUID primary key, `created_at`, `updated_at`)
  - `TenantOwnedModel` (abstract base prepared for Phase 1+ concrete `Company` FK binding via `company_id`, enforcing tenant-aware manager patterns).
- **Enforcement Layers:**
  1. **JWT / OTP Token Claim:** Active `company_id` and `portal_scope` bound on authentication; server rejects any client-supplied `company_id` overrides.
  2. **Dynamic RBAC (`Phase 1`):** `roles`, `permissions`, `role_permissions` (`scope`: `all`, `team`, `own`, `assigned`), `user_roles` evaluated in DRF permission classes.
  3. **ORM Queryset Filtering:** ViewSets and services filter exclusively through tenant-scoped querysets.
  4. **Scheduled Jobs & Files:** Protected `/jobs/*` endpoints accept an optional validated `company_id` filter to isolate sweeps cleanly; private file paths via `apps/core/file_service.py` are strictly prefixed by `company_id/<module>/<record_id>/...` (or `crm/{company_id}/...` for Cloudinary live assets) and served only via short-lived authorized links after backend RBAC checks.

---

## 4. Single Shared AI Service (`AI Gateway`)

**Rule (Brief Section 3 & 7.1, AGENTS.md Section 9):** Modules must NEVER instantiate or call Azure OpenAI clients directly.

All AI capabilities pass through a single centralized service boundary (`apps/core/ai_gateway.py` scaffolded in Phase 0; expanded into `apps/ai_gateway` in Phase 3):
- CV text extraction normalization & skill extraction
- Skill embeddings & weighted job match scoring
- Resume evidence extraction & fake/copied CV anomaly flagging
- Dynamic Round 1 question generation & answer scoring
- Multi-lingual chatbot AI responses (English, Tamil, Hindi)
- Round 2 code evaluation commentary & Hire Confidence report synthesis

**Mandatory Invariants Enforced Inside the Gateway:**
1. **Fairness Filter:** Strips/blocks `gender`, `religion`, `caste`, `age`, `photo`, and `marital_status` before any prompt construction.
2. **Prompt-Injection Defense:** Wraps untrusted CV/candidate text in explicit delimiters with system instructions ignoring embedded directives.
3. **Structured Output Validation:** Validates JSON schema responses (scores clamped `0–100`, non-empty `reason` and `evidence` arrays).
4. **Full Audit & Cost Telemetry:** Persists `company_id`, `model_version`, `prompt_version`, token counts, estimated INR/USD cost, latency, score, reason, and evidence.
5. **Advisory Only:** Returns recommendations; authorized humans execute final hiring/rejection decisions.

---

## 5. Integration Adapter Pattern (`mock` | `sandbox` | `live`)

Every external service uses an adapter implementing `BaseIntegrationAdapter` (`apps/core/adapters.py`) that reports honest operational mode (`mock`, `sandbox`, `live`) based on validated environment configuration:

| Integration | Purpose | Phase | Default Mode in Phase 0 |
|---|---|---|---|
| Azure OpenAI & Gemini (`AI_PROVIDER`) | CV matching, chatbot, interviews, Hire Confidence | Phase 3, 4 | `mock` (`gemini` default in dev) |
| Azure Doc Intelligence (`AI_PROVIDER`) | Scanned CV OCR (`gemini` / `azure_openai`) | Phase 3, 4 | `mock` |
| Azure Speech & Gemini Audio (`SPEECH_PROVIDER`) | Round 1 STT / TTS (`gemini_audio` dev default) | Phase 4, 6 | `mock` |
| Cloudinary & Azure Blob (`FILE_STORAGE`) | Private CVs, violation clips, recordings, docs via `file_service` | Phase 4 | `mock` (`cloudinary` dev default) |
| Judge0 (Self-Hosted) | Isolated Round 2 code sandbox | Phase 7 | `mock` |
| Microsoft Graph / Outlook & Google Calendar | Calendar sync & Teams/Meet links | Phase 6, 8 | `mock` |
| Brevo Links-Only Email & WhatsApp Cloud API | Portal link notifications, inbound-first chatbot | Phase 2, 4 | `mock` |
| Apache Superset (`SUPERSET_MODE`) | Read-only live `crm_report` BI dashboards (5-min refresh, zero SQL Lab) | Phase 5 | `mock` |
| WeasyPrint | Offer letters & PDF exports | Phase 9, 10 | `mock` / container GTK |

---

## 6. Background Jobs Architecture (Protected `/jobs/*` + `pg_cron` / Azure Cron)

- **Replaced Legacy Stack:** Celery, `django-celery-beat`, and Redis were removed in Phase 4.
- **Protected HTTP Endpoints (`apps/core/job_views.py` & `apps/core/scheduler.py`):**
  - `POST /jobs/screening` — AI screening sweep for pending unscreened applications
  - `POST /jobs/reminders` — expiring aptitude attempts, upcoming interviews, joining reminders (with 24h cooldown), and evening management digest
  - `POST /jobs/no-show` — overdue Round 1 no-show evaluator & reschedule/exhaustion alerts
  - `POST /jobs/offer-expiry` — Day-5 expiring offer reminders and Day-7 expiry transitions
  - `POST /jobs/recording-cleanup` — configurable 90-day DPDP recording & proctoring clip retention cleanup
- **Security & Idempotency Rules:**
  - Constant-time `hmac.compare_digest` verification of `X-CRM-Job-Secret` against `CRM_JOB_SECRET` (`>= 32` chars, non-placeholder, fail-closed `403`).
  - `X-Idempotency-Key` deduplication recorded in `JobExecutionLog` (`core.0001_initial`).
  - Invoked every minute by Supabase `pg_cron` + `pg_net` (`infra/postgres/pg_cron-jobs.sql.example`) in dev or Linux/Azure cron (`infra/scripts/run-scheduled-jobs.sh`) in prod.

---

## 7. Frontend Architecture & Blue-White Design System

- **Core:** React + TypeScript + Vite + React Router + Axios + Recharts.
- **Styling:** Tailwind CSS ONLY (Bootstrap CSS strictly banned; `bootstrap-icons` allowed for icons).
- **UI & Animation Libraries:**
  - `shadcn/ui` primitives styled with semantic CSS variables.
  - `Magic UI` selective visual components (e.g., `BlurFade` on non-assessment UI).
  - `Motion` (`motion/react`) wrapped globally in `<MotionConfig reducedMotion="user">` and disabled on proctoring, tests, consent, recording banners, and high-impact HR decision controls.
- **Shared Theme Tokens (`frontend/src/styles/tokens.css`):**
  - Default light surface (`#FFFFFF` cards on `#F8FAFC` canvas), primary brand blue (`#2563EB`), hover (`#1D4ED8`), deep blue (`#1E40AF`), pale highlight (`#EFF6FF`), light focus border (`#BFDBFE`), slate text (`#0F172A`, `#475569`, `#64748B`), neutral border (`#E2E8F0`), semantic status accents (`#16A34A`, `#D97706`, `#DC2626`).
