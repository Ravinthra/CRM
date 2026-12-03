# Apache Superset Analytics & Read-Only Reporting Architecture

**Last Updated:** 2026-12-03 (Phase 5 — Verified on SQLite & Live Docker PostgreSQL 16)  
**Authoritative References:** `AGENTS.md` §9, `Recruitment_Staffing_CRM_Requirements.docx` (Sec 3, 4A, 7.2, 8)

---

## 1. Design Principles (Zero Paid BI Licenses, Zero PII Exposure)

- **Tooling Choice:** Apache Superset (open source, zero per-seat/embed licensing fees; Power BI explicitly prohibited).
- **Live Database Connection Only:** Superset connects directly to live PostgreSQL (`Supabase` in development, `Azure Database for PostgreSQL` in production) using the dedicated **`crm_report`** role. CSV/Excel uploads, CTAS, CVAS, and DML are disabled (`allow_file_upload=False`, `allow_ctas=False`, `allow_cvas=False`, `allow_dml=False`).
- **Zero SQL Lab / Code for Analysts:** `expose_in_sqllab=False` and `AnalystReadOnly` / `CRM_Guest_ReadOnly` roles strip SQL Lab and Saved Query permissions cleanly (`infra/superset/bootstrap_superset.py`).
- **5-Minute Refresh Cadence:** `SimpleCache` (`CACHE_DEFAULT_TIMEOUT=300`), dataset cache timeout `300s`, `SUPERSET_DASHBOARD_PERIODICAL_REFRESH_LIMIT=300`, and CRM React 5-minute auto-refresh (`AnalyticsPage.tsx`) operate cleanly without Redis.

---

## 2. Read-Only PostgreSQL Account (`crm_report`) & 10 Anonymized Reporting Views

Defined in [`backend/apps/analytics/views_sql.py`](file:///d:/Rv/IQ/CRM/backend/apps/analytics/views_sql.py), migrated via `analytics.0001_initial` & `analytics.0002_superset_reporting_views`, and locked down in [`infra/postgres/init-users.sql.example`](file:///d:/Rv/IQ/CRM/infra/postgres/init-users.sql.example):

`crm_report` has `SELECT` **only** on these 10 anonymized views and fails closed (`SQLSTATE 42501: InsufficientPrivilege`) on all base tables (`candidates`, `users`, `offers`, `onboarding_documents`, `proctoring_violations`, `interview_recordings`, `recruitment_costs`, `clients`):

1. `v_report_job_funnel` — Open/closed job pipeline counts, shortlisted/beyond, joined, dropped (`company_id`, `job_id`, `job_title`, `department`, `job_status`, `is_agency_job`).
2. `v_report_source_quality` — Applications, joinings, and fixed source cost by source code/name.
3. `v_report_recruiter_performance` — Staff recruiter open jobs, handled applications, and joinings.
4. `v_report_pipeline_daily` — Daily application stage breakdown by `activity_date`, job, recruiter, source, and agency flag.
5. `v_report_round_scores` — Per-application de-duplicated aggregates for Screening avg, Aptitude completed/passed/avg, **pending integrity reviews**, Round 1 avg, Round 2 avg, and Hire Confidence avg.
6. `v_report_offers_joinings_kpi` — Offers sent/accepted/declined/expired/pending-approval, joined/not-joined/pending counts, and average **Time-to-Hire** (days) — zero `annual_ctc_inr` or encrypted CTC fields.
7. `v_report_cost_per_hire` — Recruitment cost ledger totals grouped by `cost_date`, `job_id`, `recruiter_id`, `source_code`, `category` enum — zero free-text descriptions.
8. `v_report_ai_spend_daily` — Daily AI gateway evaluation count, prompt/completion tokens, and INR spend by `module` and `adapter_mode`.
9. `v_report_client_agency_summary` — Shared candidate review outcomes (`shared`, `approved`, `rejected`, `pending`) by `client_id`, `client_name`, `job_id`, and `activity_date` — zero client email or candidate identity.
10. `v_report_interviews_schedule` — Round 1 and HR interview volume, completed counts, and no-show counts by `interview_date`, `job_id`, `recruiter_id`, `interviewer_id`.

---

## 3. CRM API, Embedded Guest Token & Server-Enforced Tenant/Role RLS

- **Backend Endpoints:**
  - `GET /api/v1/analytics/dashboard/` & `/reconcile/` & `/export/` (`export_format=xlsx|pdf`): Live KPIs, role-scoped `filter_options` (Jobs, Recruiters, Clients, Sources), SQL view reconciliation, and Excel/PDF exports (`backend/apps/analytics/services.py`, `views.py`).
  - `GET /api/v1/analytics/superset/`: Staff guest-token / preview metadata (`HasDynamicRBACPermission`, `dashboards.read`).
  - `GET /api/v1/client/analytics/superset/`: Agency Client Portal guest-token / preview (`IsClientPortalUser`).
- **Strict Tenant & Role Lock (`backend/apps/analytics/superset.py`):**
  - Client query overrides (`?company_id=...`, `?recruiter_id=...`, `?rls=...`) are ignored completely.
  - Every guest token enforces `company_id = '<authenticated_company_uuid>'` server-side.
  - `Recruiter`/`Interviewer` (`scope="own"`) is locked to own `recruiter_id`; `Client` portal users are locked strictly to their verified `client_id` + `is_agency_job = TRUE` (fail-closed `1 = 0` if unlinked); `Candidate` accounts are rejected `403`.
- **Frontend Components:** [`SupersetEmbedCard.tsx`](file:///d:/Rv/IQ/CRM/frontend/src/components/SupersetEmbedCard.tsx) wraps `@superset-ui/embedded-sdk` inside [`AnalyticsPage.tsx`](file:///d:/Rv/IQ/CRM/frontend/src/pages/AnalyticsPage.tsx) and [`ClientPortalPage.tsx`](file:///d:/Rv/IQ/CRM/frontend/src/pages/ClientPortalPage.tsx), reporting `mock` vs `live` honestly (`SupersetAdapter` in `apps/core/adapters.py`).

---

## 4. Running Superset Locally with Docker Compose

1. Populate `SUPERSET_SECRET_KEY`, `SUPERSET_CRM_REPORT_SQLALCHEMY_URI`, `SUPERSET_DASHBOARD_ID`, `SUPERSET_GUEST_USERNAME`, and `SUPERSET_GUEST_PASSWORD` in local `.env` (never commit `.env`).
2. Start the stack (`docker compose up superset`) on port `8088`; [`infra/superset/superset_config.py`](file:///d:/Rv/IQ/CRM/infra/superset/superset_config.py) & [`infra/superset/bootstrap_superset.py`](file:///d:/Rv/IQ/CRM/infra/superset/bootstrap_superset.py) register `CRM_PostgreSQL_Report` (`crm_report`), all 10 `v_report_*` views, 5-minute refresh, and non-coding roles automatically.
3. Set `SUPERSET_MODE=live` in `.env` once Superset is running and a dashboard UUID is created so the CRM embeds live Superset charts via guest token.
