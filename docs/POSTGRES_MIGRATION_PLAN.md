# PostgreSQL Migration Plan (MySQL 8 -> Supabase PostgreSQL Dev / Azure PostgreSQL Prod)

**Authoritative Source:** `Recruitment_Staffing_CRM_Requirements.docx` (Sec 3, 3B, 3C, 4A)  
**Baseline Commit:** `65ea0e9`  
**Status:** Phases 3 & 4 Complete (PostgreSQL Verified; Celery/Redis/MySQL Decommissioned)

---

## 1. Current MySQL & Celery Dependency Inventory

### 1.1 MySQL References (16 files)
- `backend/requirements.txt`: `PyMySQL>=1.1.1,<2.0`
- `backend/config/__init__.py`: `pymysql.install_as_MySQLdb()` shim
- `backend/config/settings/base.py`: `django.db.backends.mysql`, `utf8mb4`, `STRICT_TRANS_TABLES`
- `backend/config/settings/staging.py`: enforces `ENGINE == "django.db.backends.mysql"`, `DB_SSL_CA`
- `backend/apps/analytics/views_sql.py`: `create_mysql_reporting_views` / `drop_mysql_reporting_views` checking `schema_editor.connection.vendor != "mysql"` and MySQL `OperationalError(1142)`
- `backend/apps/core/readiness.py` & `backend/apps/core/views.py`: MySQL readiness checks
- `docker-compose.yml`: `mysql:8.0` service + `infra/mysql/init-users.sql.example`
- `infra/azure/staging.bicep`: `Microsoft.DBforMySQL/flexibleServers@2023-12-30`
- `.github/workflows/ci.yml`: `mysql:8.0` service + `TEST_USE_MYSQL=true`
- `backend/tests/test_phase0_foundation.py`, `test_phase10_analytics_privacy.py`, `test_phase11_staging_readiness.py`

### 1.2 Celery / Redis References (20 files)
- `backend/requirements.txt`: `celery>=5.4.0,<6.0`, `redis>=5.2.0,<7.0`, `django-celery-beat>=2.7.0,<3.0`
- `backend/config/celery.py`, `backend/config/__init__.py`, `backend/config/settings/base.py` (`CELERY_BEAT_SCHEDULE`, `django_celery_beat`)
- Task modules: `apps/{analytics,aptitude,assessments,candidates,chatbot,core,hiring,interviews,jobs,offers,privacy,tenants}/tasks.py`
- `docker-compose.yml` (`redis`, `celery-worker`, `celery-beat`), `infra/azure/staging.bicep` (`redisCache`), `.github/workflows/ci.yml` (`redis:7-alpine`)

---

## 2. PostgreSQL Compatibility Audit

| Area | Current State | PostgreSQL Action Required | Risk |
|---|---|---|---|
| **Driver & Connection** | `PyMySQL` + `DB_HOST/PORT/NAME/USER/PASSWORD` | Add `psycopg[binary]>=3.2,<4.0` (or `dj-database-url`) supporting `DATABASE_URL` with `sslmode=require` for Supabase & Azure PostgreSQL. | Low |
| **UUID & JSONField** | Standard Django `UUIDField(primary_key=True)` and `JSONField` across 15 apps | Native `uuid` and `jsonb` in PostgreSQL — fully compatible. Verify `migrations/0001_initial.py` on fresh PostgreSQL DB. | Low |
| **Indexes & Constraints** | `UniqueConstraint` and `models.Index` with explicit names | Compatible; verify index name length (<= 63 chars in PostgreSQL). | Low |
| **Transactions & Locking** | `select_for_update()` in `apps/accounts/services.py` and `apps/interviews/services.py` | Supported natively in PostgreSQL inside `@transaction.atomic`. | Low |
| **Raw SQL Reporting Views** | `apps/analytics/views_sql.py` checks `vendor == "mysql"` and catches `OperationalError(1142)` | Update to `vendor == "postgresql"` (or support both during transition), use PostgreSQL `CREATE OR REPLACE VIEW`, and catch `psycopg.errors.InsufficientPrivilege` / SQLSTATE `42501`. | Medium |
| **Migrations** | 18 migration files across 14 apps (`core` has 0) | Run `python manage.py migrate` on a clean PostgreSQL 15/16 instance in Phase 3 to prove zero MySQL-isms. | Medium |

---

## 3. Five Least-Privilege PostgreSQL Roles (Brief Sec 4A)

To be provisioned via `infra/postgres/init-users.sql.example` on both Supabase (dev) and Azure PostgreSQL Flexible Server (prod):
1. **`crm_app`** (Django runtime): `SELECT, INSERT, UPDATE, DELETE` on CRM tables only. **No** `CREATE`, `ALTER`, `DROP`, `GRANT`, or `TRUNCATE`.
2. **`crm_migrate`** (CI/CD `manage.py migrate`): `CREATE, ALTER, INDEX` on `public` schema.
3. **`crm_report`** (Apache Superset): `SELECT` **only** on `v_report_*` views. Zero access to base tables (`candidates`, `users`, `offers`, `onboarding_documents`, `interview_recordings`, etc.).
4. **`crm_backup`** (`pg_dump`): Read-only backup role.
5. **`crm_admin`** (DBA emergency): Full access, all usage logged.

---

## 4. Scheduler Replacement (`pg_cron` + `pg_net` -> Azure Cron)

Replace `CELERY_BEAT_SCHEDULE` with 5 protected Django HTTP endpoints (`POST /jobs/...`) authenticated via `X-CRM-Job-Secret` (constant-time `hmac.compare_digest`), idempotent per window, and tenant-scoped:
- `/jobs/screening`
- `/jobs/reminders`
- `/jobs/no-show`
- `/jobs/offer-expiry`
- `/jobs/recording-cleanup`

In Supabase dev, `pg_cron` + `pg_net` invoke these endpoints every minute. In Azure prod, Linux `cron` (or Azure scheduler) invokes the exact same endpoints.

---

## 5. Phased Execution & Rollback Strategy

1. **Phase 3 (Completed & Verified):** Added `psycopg[binary]>=3.2,<4.0` and zero-dependency `parse_database_url()` (`DATABASE_URL` supporting Supabase PgBouncer port `6543` `DISABLE_SERVER_SIDE_CURSORS=True` / `CONN_MAX_AGE=0`, `sslmode=require`, and `sslrootcert`), switched default/staging DB target to `django.db.backends.postgresql`, ported `apps/analytics/views_sql.py` (`CREATE OR REPLACE VIEW v_report_*` with `pgcode == "42501"` privilege guard) & `reconcile_analytics_with_sql`, fixed PostgreSQL `select_for_update()` nullable `LEFT OUTER JOIN` (`apps/accounts/services.py`), added `infra/postgres/init-users.sql.example`, updated `.github/workflows/ci.yml` to `postgres:16`, and verified all migrations, `seed_synthetic_data`, `verify_staging_readiness`, 5-role isolation (`crm_report`/`crm_app`), and `68/68` backend `pytest` tests against live PostgreSQL 16.
2. **Phase 4 (Completed & Verified):** Implemented the 5 protected, idempotent, tenant-scoped `/jobs/{screening,reminders,no-show,offer-expiry,recording-cleanup}` endpoints (`apps/core/scheduler.py`, `apps/core/job_views.py`, `JobExecutionLog` via `core.0001_initial`), Supabase `pg_cron` + `pg_net` script (`infra/postgres/pg_cron-jobs.sql.example`), Linux/Azure cron script (`infra/scripts/run-scheduled-jobs.sh`), single shared `file_service` (`cloudinary` | `azure_blob`), and Gemini text/audio adapters in `ai_service` (`gemini` / `gemini_audio` | `azure_openai` / `azure_speech`). Converted all 11 domain task modules to pure-Python `apps/*/jobs.py` helpers, removed `celery`, `django-celery-beat`, `redis`, `PyMySQL` from `requirements.txt` & `.venv`, deleted `backend/config/celery.py`, all `apps/*/tasks.py`, and `infra/mysql/init-users.sql.example`, removed `mysql`/`redis`/`celery` from `docker-compose.yml` & CI, and verified **`72/72` backend tests pass on both SQLite & live PostgreSQL 16** alongside frontend lint/typecheck/tests/build.
3. **Data Policy:** Development Supabase uses **synthetic data only** (`manage.py seed_synthetic_data`). Never copy real candidate PII to Supabase.
