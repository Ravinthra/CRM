# Recruitment & Staffing CRM

Secure, multi-tenant, AI-assisted Recruitment & Staffing CRM built incrementally in phase-gated delivery from `Recruitment & Staffing CRM – Project Brief for Developers` (v1.0).

## Repository Layout

- `backend/` — Python 3.12 + Django 5.2 LTS + DRF + SimpleJWT + Celery + Redis + `drf-spectacular` (OpenAPI 3 / Swagger) + MySQL 8 configuration.
- `frontend/` — React + TypeScript + Vite + Tailwind CSS (Blue & White design tokens) + shadcn/ui primitives + Magic UI (`BlurFade`) + Motion (`motion/react`) + Bootstrap Icons + Axios + React Router + Recharts.
- `docs/` — Requirements traceability, architecture, roadmap, ADRs/decisions, and security threat model.
- `infra/` — MySQL 8 least-privilege user bootstrap script (`init-users.sql.example`).
- `.github/workflows/` — CI checks against MySQL 8 + Redis + Node 24.

## Prerequisites

- **Recommended (Full Stack with MySQL 8 & Redis):** Docker Desktop + Docker Compose
- **Local Native Toolchain:** Python 3.12 (or `uv`), Node.js 24+, MySQL 8.0, Redis 7

## Quick Start with Docker Compose (MySQL 8 + Redis + Django + Celery + React)

```bash
cp .env.example .env
# Edit .env with local non-production passwords (never commit .env)
docker compose up --build
```

Services:
- Frontend: `http://localhost:5173`
- Backend API & Health: `http://localhost:8000/api/v1/health/`
- Swagger UI: `http://localhost:8000/api/docs/`

## Local Development Setup (Without Docker)

### 1. Backend

```powershell
cd backend
uv python install 3.12
uv venv --python 3.12 .venv
.venv\Scripts\pip install -r requirements-dev.txt  # or: uv pip install --python .venv\Scripts\python.exe -r requirements-dev.txt
```

Set `.env` for MySQL 8 (or set `ALLOW_SQLITE_FALLBACK=true` strictly for offline local Phase 0 smoke checks when MySQL is unavailable locally):

```powershell
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py seed_synthetic_data --check-only
.venv\Scripts\python.exe manage.py runserver 8000
```

Run backend lint, OpenAPI schema validation, and unit tests:

```powershell
.venv\Scripts\ruff.exe check .
.venv\Scripts\python.exe manage.py spectacular --validate --file openapi.yaml
.venv\Scripts\pytest.exe -v
```

### 2. Frontend

```powershell
cd frontend
npm install
npm run lint
npm test
npm run build
npm run dev
```

### 3. Playwright End-to-End Smoke Tests

Start backend (`8000`) and frontend (`5173`), then run:

```powershell
cd frontend
npx playwright install chromium
npm run test:e2e
```

## Git Branching & Delivery Rules

- Never commit directly to `main` or commit `.env` / real PII.
- Work strictly one approved phase per feature branch (e.g., `feature/phase-0-scaffold`).
- See `docs/roadmap.md`, `docs/requirements-traceability.md`, `docs/DECISIONS.md`, and `docs/SECURITY.md`.
