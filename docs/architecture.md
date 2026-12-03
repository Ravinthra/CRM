# System Architecture — Recruitment & Staffing CRM

**Last Updated:** 2026-12-03 (Phase 3 — PostgreSQL Migration Complete; Legacy MySQL/Celery Cleanup in Phase 4)  
**Target Stack (27 Nov 2026 Brief):** React + TypeScript + Tailwind CSS (no Bootstrap CSS) | Python + Django + DRF + SimpleJWT + `py_webauthn` + `pyotp` | Supabase PostgreSQL (dev) / Azure PostgreSQL Flexible Server B1MS (prod) | Protected `/jobs/...` + `pg_cron`/`pg_net` (dev) / Azure cron (prod) | Gemini & Cloudinary (dev) -> Azure OpenAI, Azure Speech & Azure Blob (prod) | Apache Superset (read-only `crm_report`) | Brevo (links-only email) | Judge0 + Monaco

> **Migration Status (Phase 3):** Django runtime, `DATABASE_URL`/Supabase pooler support, staging TLS validation, reporting views (`v_report_*`), 5-role SQL grants (`infra/postgres/init-users.sql.example`), CI (`postgres:16`), and Zero-OTP Password/Passkey/TOTP auth are now active and verified on PostgreSQL 16. Celery/Redis replacement (`/jobs/...`) and legacy MySQL/Redis container removal remain scheduled for Phases 4 & 7. See [UPDATED_REQUIREMENTS_GAP_ANALYSIS.md](file:///d:/Rv/IQ/CRM/docs/UPDATED_REQUIREMENTS_GAP_ANALYSIS.md) and [POSTGRES_MIGRATION_PLAN.md](file:///d:/Rv/IQ/CRM/docs/POSTGRES_MIGRATION_PLAN.md).

---

## 1. Repository & Monorepo Layout

```text
CRM/
├── AGENTS.md                       # Persistent engineering, design, and phase-gate rules
├── ANTIGRAVITY_MASTER_PROMPT.md    # Master execution prompt
├── README.md                       # Local developer setup, test, lint, and docker instructions
├── docker-compose.yml              # Local/dev MySQL 8, Redis 7, Backend, Celery, Frontend orchestration
├── .env.example                    # Placeholder-only environment configuration template
├── .gitignore
├── .github/workflows/ci.yml        # Automated CI lint, typecheck, backend tests, build, Playwright smoke
├── .github/workflows/deploy-staging.yml # Manual approval-gated staging container build & deploy workflow
├── docs/
│   ├── architecture.md
│   ├── DECISIONS.md
│   ├── requirements-traceability.md
│   ├── roadmap.md
│   ├── RUNBOOK-STAGING-ROLLBACK.md
│   └── SECURITY.md
├── infra/
│   ├── azure/
│   │   ├── staging.bicep           # Azure Container Apps, Key Vault, Private Blob, MySQL 8, Redis, internal Judge0
│   │   └── staging.parameters.example.json
│   ├── postgres/
│   │   └── init-users.sql.example  # Least-privilege PostgreSQL 16 roles (crm_app, crm_migrate, crm_report, crm_backup, crm_admin)
│   ├── mysql/
│   │   └── init-users.sql.example  # Legacy Phase 3 rollback MySQL roles (scheduled for Phase 4 removal)
│   └── scripts/
│       ├── backup-restore-drill.ps1
│       └── backup-restore-drill.sh
├── backend/
│   ├── Dockerfile                  # Non-root Gunicorn + WeasyPrint GTK/Pango runtime image
│   ├── manage.py
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── config/
│   │   ├── celery.py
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
   - Authentication: Separate Email OTP session token (`portal_scope = "client"`), completely barred from staff routes and unshared candidates.
3. **Candidate Portal & Career Site (`/careers/*`, `/candidate/*` -> Phase 1, 2, 4, 5, 6, 7, 9, 10):**
   - Role: `Candidate`.
   - Authentication: Public career browsing + Email OTP login (`portal_scope = "candidate"`) for personal profile, chatbot history, tests, interviews, offers, and onboarding documents.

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
  4. **Async Workers & Files:** Every Celery task accepts `company_id` explicitly and re-validates object ownership inside the worker; Azure Blob object paths are prefixed by `company_id/<module>/<record_id>/...` and served only via short-lived authorized links after backend RBAC checks.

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
| Azure OpenAI (Chat + Embeddings) | CV matching, chatbot, interviews, Hire Confidence | Phase 3+ | `mock` (placeholder credentials) |
| Azure Document Intelligence | Scanned CV OCR | Phase 3 | `mock` |
| Azure Speech | Round 1 STT / TTS | Phase 6 | `mock` |
| Azure Blob Storage | Private CVs, violation clips, recordings, onboarding docs | Phase 2+ | `mock` (local safe storage in dev) |
| Judge0 (Self-Hosted) | Isolated Round 2 code sandbox | Phase 7 | `mock` (not yet provisioned) |
| Microsoft Graph / Outlook & Google Calendar | Calendar sync & Teams/Meet links | Phase 6, 8 | `mock` |
| Email (SMTP/Outlook), MSG91 SMS, WhatsApp Cloud API | Notifications, OTPs, Chatbot | Phase 1, 2, 4 | `mock` |
| WeasyPrint | Offer letters & PDF exports | Phase 9, 10 | `sandbox` / local library |

---

## 6. Background Jobs Architecture (Celery + Redis)

- **Broker & Result Backend:** Redis (`CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`).
- **Task Design Rules:**
  - Idempotent execution (safe under retry/webhook replay).
  - Bounded `time_limit` and `soft_time_limit`.
  - Explicit `company_id` argument for tenant isolation and logging.
  - Phase 0 includes `core.ping` diagnostic task to verify Celery worker registration and serialization.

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
