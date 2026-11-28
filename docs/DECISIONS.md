# Architecture Decisions & Open Questions (`DECISIONS.md`)

**Last Updated:** 2026-11-27 (Phase 0)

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

---

## Unresolved Questions & Ambiguities in Brief (Requiring PM / User Confirmation)

| ID | Topic | Ambiguity / Conflict | Proposed Default (Until Confirmed) | Target Phase |
|---|---|---|---|---|
| Q-001 | `team` RBAC Scope | Brief Section 4A `role_permissions` table lists `scope (all / team / own / assigned)`, whereas the user role summary mentions `own` and `assigned` without defining team membership structure. | Add an optional `team` / `department` and `reports_to` field on Staff profiles in Phase 1; treat `team` as users sharing the same department/manager when assigned, otherwise fall back to `own`. | Phase 1 |
| Q-002 | Cost-per-Hire Inputs | Brief Section 7.2 requires `cost-per-hire` on the dashboard, but no table defines recruitment expenses (job board spend, agency fee, recruiter cost, AI token spend). | Add a lightweight `recruitment_costs` ledger per job/source (plus automated `ai_evaluations` token cost rollup) in Phase 2/10, and surface the exact formula in analytics tooltips. | Phase 2 / 10 |
| Q-003 | Client Access to Recordings | Brief Table 4A states `Recordings and transcripts` for Client: `R (if allowed)`. | Add an explicit per-company and per-job boolean `allow_client_recording_access` (default `False` for privacy) configurable by Admin/HR Manager and audited on every view. | Phase 8 |
| Q-004 | Super Admin Tenant Access | Brief `roles` table defines `Super Admin for our support team`, distinct from tenant `Admin`. | Keep `Super Admin` strictly platform-support scoped (health, tenant provisioning, audit metadata) without unlogged access to candidate PII/recordings; require explicit support-session audit entry if troubleshooting is ever enabled. | Phase 1 |
| Q-005 | Browser Phone Detection | Brief Section 6.2 lists `phone detected` among browser proctoring violations alongside MediaPipe face detection. | Implement client-side MediaPipe / TFJS object-detection hook (best-effort browser check) + frame snapshot capture for recruiter verification, never triggering automated rejection. | Phase 5 |
