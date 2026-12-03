# Recruitment & Staffing CRM

Secure, multi-tenant, AI-assisted Recruitment & Staffing CRM built incrementally through phase-gated delivery (Phases 0–11) based on `Recruitment & Staffing CRM – Project Brief for Developers` (v1.0).

---

## Key Capabilities & Portals

- **Three Isolated Portals:**
  - **Staff Workspace (`/app/*`):** Password + Passkey / `pyotp` Authenticator JWT authentication + dynamic DB-driven RBAC (`roles`, `permissions`, `role_permissions`, `user_roles` with `all` / `team` / `own` / `assigned` scopes) for `Admin`, `HR Manager`, `Recruiter`, `Interviewer`, `Management` (read-only dashboards/exports), plus isolated platform `Super Admin`. Zero OTPs.
  - **Agency Client Portal (`/client/*`):** Recruiter-issued 24-hour direct setup code onboarding to Password + Passkey login; raise client job requisitions, approve pending agency jobs, review strictly shared candidates, verify permitted recordings, and approve/reject for HR interview.
  - **Career Site & Candidate Portal (`/careers/*`, `/candidate/*`):** Public job board + Password/Passkey portal for chatbot intake (English/Tamil/Hindi), proctored aptitude testing, consented Round 1 AI interviews, Round 2 coding/practical assessments, Passkey offer acceptance/decline, 7-document onboarding uploads, and self-service DPDP Act 2023 JSON export & data erasure.
- **Full Hiring Pipeline & Hardening:**
  - AI Resume Screening via one Shared AI Gateway (`apps.ai_gateway`, protected attributes stripped, evidence citations, blind screening mode, fake-CV flags, reasoned overrides).
  - Browser Proctoring (camera/mic/screen-share gates, ID photo verification, 9 violation types, clip/screenshot evidence, 3-strike policy, recruiter integrity review).
  - Round 1 AI Interview (`35/25/20/10/10` weighted scoring, adaptive follow-ups, explicit `"I agree"` consent) & Round 2 Coding/Practical Workspace (bundled Monaco Editor + isolated Judge0 sandbox + plagiarism detection).
  - Offer Letters (encrypted annual INR CTC, HR Manager approval gate, WeasyPrint/fallback PDF, Day-5 reminder/7-day expiry, Passkey confirmation capturing timestamp/device/IP) & 7-doc Onboarding + live Analytics, Excel/PDF exports, SQL reconciliation, anonymized PostgreSQL reporting views (`v_report_*`), and 90-day DPDP retention sweeps.

---

## Repository Layout

```text
CRM/
├── .github/workflows/
│   ├── ci.yml                     # Lint, typecheck, OpenAPI, PostgreSQL 16 pytest, unit tests & build
│   └── deploy-staging.yml         # Manual workflow_dispatch deploy & smoke gate (environment: staging)
├── backend/
│   ├── Dockerfile                 # Non-root Gunicorn + WeasyPrint Pango/GTK runtime image
│   ├── manage.py
│   ├── pyproject.toml             # Ruff + Pytest (config.settings.test) configuration
│   ├── requirements.txt           # Production Python deps (Django 5.2, DRF, psycopg, webauthn, openpyxl, WeasyPrint)
│   ├── requirements-dev.txt
│   ├── config/
│   │   ├── urls.py                # Swagger/ReDoc + /jobs/* scheduler + /api/v1/* (15 domain apps)
│   │   └── settings/
│   │       ├── base.py            # Shared settings + DATABASE_URL parser (Supabase/Azure PG) + job secret/provider switches
│   │       ├── local.py
│   │       ├── test.py
│   │       ├── staging.py         # Strict PostgreSQL (sslmode=require), HTTPS/HSTS, Key Vault, WhiteNoise manifest
│   │       └── prod.py            # Extends staging.py; rejects localhost origins
│   ├── apps/                      # core, accounts, rbac, tenants, ai_gateway, candidates, jobs, chatbot,
│   │                              # aptitude, interviews, assessments, hiring, offers, analytics, privacy
│   └── tests/                     # Automated backend security, auth, PG parity & Phase 4 tests
├── frontend/
│   ├── Dockerfile                 # Multi-stage Vite build -> nginx:1.27-alpine SPA
│   ├── nginx/default.conf         # Security headers & SPA try_files routing
│   ├── package.json
│   ├── playwright.config.ts
│   ├── e2e/                       # Playwright Chromium E2E suites (Desktop/Tablet/Phone)
│   └── src/                       # Blue & White Tailwind/shadcn/MagicUI/Motion React workspace
├── infra/
│   ├── azure/
│   │   ├── staging.bicep          # Azure PostgreSQL Flexible Server (B1MS, 32 GB) + 8 GB Linux VM + Key Vault + Blob IaC
│   │   ├── staging.parameters.example.json
│   │   ├── docker-compose.prod.yml # Production React/Nginx, Django (crm_app), Judge0, Superset & loopback cron
│   │   └── nginx.prod.conf        # Reverse proxy locking /jobs/* publicly (403) while routing /api/ & /superset/
│   ├── postgres/
│   │   ├── init-users.sql.example # Least-privilege PostgreSQL roles: crm_app, crm_migrate, crm_report (10 views), crm_backup, crm_admin
│   │   └── pg_cron-jobs.sql.example # Supabase pg_cron + pg_net 1-minute HTTP cron setup for /jobs/*
│   ├── superset/
│   │   ├── superset_config.py     # Apache Superset SimpleCache 300s, Embedded SDK, zero Redis
│   │   └── bootstrap_superset.py  # Read-only crm_report connection & SQL Lab removal
│   └── scripts/
│       ├── backup-restore-drill.ps1
│       ├── backup-restore-drill.sh
│       └── run-scheduled-jobs.sh  # Production Linux/Azure cron invocation script for /jobs/*
├── docs/
│   ├── architecture.md
│   ├── DECISIONS.md               # ADRs 001–025
│   ├── DEPLOYMENT-AZURE.md        # Azure PostgreSQL B1MS + 8 GB Linux host provisioning, quota & TLS guide
│   ├── PROVIDER_SWITCHING.md      # .env switching for Gemini/Cloudinary (dev) <-> Azure (prod)
│   ├── SUPERSET_ANALYTICS.md      # Apache Superset 10-view crm_report & RLS embedding guide
│   ├── requirements-traceability.md
│   ├── roadmap.md
│   ├── RUNBOOK-STAGING-ROLLBACK.md
│   └── SECURITY.md
├── .env.example                   # Placeholder environment variables only (never commit .env)
├── docker-compose.yml
└── AGENTS.md
```

---

## Prerequisites

- **Recommended Infrastructure:** Supabase PostgreSQL (dev) or local Docker PostgreSQL 16 + Docker Compose
- **Local Toolchains:** Python `3.12` (with `uv`), Node.js `24+`, PostgreSQL `16` (or `DATABASE_URL`)

---

## Quick Start with Docker Compose

```bash
cp .env.example .env
# Populate local non-production passwords and secrets in .env (never commit .env)
docker compose up --build
```

Key endpoints:
- **Frontend Portal Hub:** `http://127.0.0.1:5173`
- **Public System Readiness:** `http://127.0.0.1:5173/system-readiness`
- **Health (Liveness / Strict Readiness):** `http://127.0.0.1:8000/api/v1/health/` & `/api/v1/health/ready/`
- **OpenAPI / Swagger UI / ReDoc:** `http://127.0.0.1:8000/api/docs/` & `/api/redoc/`

---

## Local Development Setup (Without Full Container Stack)

### 1. Backend (Django 5.2 + DRF + PostgreSQL 16)

```powershell
cd backend
uv python install 3.12
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-dev.txt
```

Migrate PostgreSQL (`DATABASE_URL` pointing to Supabase or local Docker PostgreSQL 16) and seed synthetic multi-tenant demo data (`acme-staffing-synth` and `horizon-tech-synth`, synthetic `.example.test` / `+9190000xxxxx` identities only):

```powershell
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py seed_synthetic_data
.venv\Scripts\python.exe manage.py verify_staging_readiness
```

Start Django API (scheduled background jobs run cleanly via `/jobs/*` triggered by Supabase `pg_cron` + `pg_net` in dev or Linux cron [`infra/scripts/run-scheduled-jobs.sh`](infra/scripts/run-scheduled-jobs.sh) in prod, without Celery or Redis):

```powershell
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Run backend verification checks:

```powershell
.venv\Scripts\ruff.exe check .
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.venv\Scripts\python.exe manage.py spectacular --validate
# Run all backend tests against live PostgreSQL 16 (example: Docker postgres:16 mapped to 5433)
$env:TEST_USE_POSTGRES="true"; $env:TEST_DATABASE_URL="postgresql://crm_admin:your-test-password@127.0.0.1:5433/crm_db?sslmode=disable"; $env:JUDGE0_MODE="mock"
.venv\Scripts\pytest.exe -v
```

### 2. Frontend (React + TypeScript + Vite + Tailwind CSS)

```powershell
cd frontend
npm ci
npm run lint
node .\node_modules\typescript\bin\tsc -b
npm test
# Production build (4 GB heap recommended for Monaco Editor worker bundling)
node --max-old-space-size=4096 .\node_modules\vite\bin\vite.js build
# Start Vite dev server
node .\node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173
```

### 3. Playwright End-to-End Suites (Phases 0–11)

Start Django (`127.0.0.1:8000` with `DJANGO_DEBUG=true`, `MOCK_MAILBOX_FILE=tmp_mock_mailbox.json` inside `backend/`, and `JUDGE0_MODE=mock`) and Vite (`127.0.0.1:5173`), then run:

```powershell
cd frontend
npx playwright install chromium
npm run test:e2e
```

---

## Staging, Backup Drill & Integration Honesty

- **Adapter Transparency (`mock` vs `sandbox` vs `live`):** External paid/cloud services (`Gemini`, `Gemini Audio`, `Cloudinary`, `Azure OpenAI`, `Azure Document Intelligence`, `Azure Speech`, `Azure Blob Storage`, `Microsoft Graph`, `Google Calendar`, `Brevo`, `WhatsApp Cloud API`, standalone `Judge0`, `Apache Superset`, and `Microsoft Marketplace`) default to `mock` locally and never claim `live` status without valid non-placeholder credentials. Switch dev <-> prod providers cleanly via `.env` (`AI_PROVIDER`, `SPEECH_PROVIDER`, `FILE_STORAGE`) per [`docs/PROVIDER_SWITCHING.md`](docs/PROVIDER_SWITCHING.md) and configure live Superset BI (`SUPERSET_MODE=live`) per [`docs/SUPERSET_ANALYTICS.md`](docs/SUPERSET_ANALYTICS.md). On Windows hosts missing native GTK/Pango libraries, PDF exports use an internal `%PDF-1.4` fallback (`weasyprint_pdf: mock`), while [`backend/Dockerfile`](backend/Dockerfile) packages Pango/GTK libs for live container rendering.
- **PostgreSQL Backup & Restore Drill:** Validate dump checksums, scratch restore parity, and cleanup using:
  - PowerShell / Docker: [`infra/scripts/backup-restore-drill.ps1`](infra/scripts/backup-restore-drill.ps1)
  - Bash / Staging: [`infra/scripts/backup-restore-drill.sh`](infra/scripts/backup-restore-drill.sh)
- **Staging Provisioning & Rollback:** Follow [`docs/DEPLOYMENT-AZURE.md`](docs/DEPLOYMENT-AZURE.md), [`docs/RUNBOOK-STAGING-ROLLBACK.md`](docs/RUNBOOK-STAGING-ROLLBACK.md), and [`.github/workflows/deploy-staging.yml`](.github/workflows/deploy-staging.yml). Live Azure deployments and Marketplace billing activation require explicit operator approval and provisioned Key Vault / Partner Center secrets.

---

## Privacy, Security & Git Policy

- **Synthetic Data Only:** Never commit `.env`, parameter secret files, private storage assets, recordings, candidate PII, certificates, or real CVs.
- **Workflow Governance:** Follow phase-gated delivery rules in [`AGENTS.md`](AGENTS.md), review architecture decisions in [`docs/DECISIONS.md`](docs/DECISIONS.md), and track requirement verification in [`docs/requirements-traceability.md`](docs/requirements-traceability.md).
