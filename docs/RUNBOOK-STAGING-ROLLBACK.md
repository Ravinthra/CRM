# Staging & Production Deployment, Backup/Restore & Rollback Runbook

**Environment Target:** Azure Database for PostgreSQL Flexible Server (`Standard_B1ms`, `32 GB`, TLS enforced) + Azure Linux Server (`8 GB` RAM target, Ubuntu `24.04 LTS`) running Vite React/Nginx, Django/Gunicorn (`crm_app`), isolated Judge0 sandbox, Apache Superset (`crm_report`, `SimpleCache` `300s`, no SQL Lab), and `/jobs/*` cron scheduler (`infra/scripts/run-scheduled-jobs.sh`) + Private Azure Blob Storage + Azure Key Vault + Azure OpenAI & Azure Speech

See [DEPLOYMENT-AZURE.md](file:///d:/Rv/IQ/CRM/docs/DEPLOYMENT-AZURE.md) for SKU quota validation, HTTPS TLS setup, and role creation.

---

## 1. Pre-Deployment Verification Checklist (Must Pass Before Approval)

1. Verify CI green on release candidate branch (`backend` pytest on PostgreSQL `16` + `frontend` ESLint/TSC/Vitest/Vite build + Playwright E2E + Bicep compilation).
2. Run strict Django readiness verification against PostgreSQL:
   ```bash
   DJANGO_SETTINGS_MODULE=config.settings.staging python manage.py check --deploy
   DJANGO_SETTINGS_MODULE=config.settings.staging python manage.py migrate --plan
   DJANGO_SETTINGS_MODULE=config.settings.staging python manage.py verify_staging_readiness --strict
   ```
3. Confirm PostgreSQL least-privilege roles provisioned using [init-users.sql.example](file:///d:/Rv/IQ/CRM/infra/postgres/init-users.sql.example):
   - `crm_migrate`: schema DDL + reporting views (`10` `v_report_*` anonymized views in `analytics.0001` & `0002`)
   - `crm_app`: runtime DML only (zero `CREATE`, `ALTER`, `DROP`, or `GRANT`)
   - `crm_report`: read-only `SELECT` restricted exclusively to `public.v_report_*` anonymized views (used by Apache Superset)
   - `crm_backup`: read-only backup + dump execution
4. Verify secrets live exclusively inside Azure Key Vault (`AZURE_KEY_VAULT_NAME`), never committed to `.env`, Bicep files, or Git history.

---

## 2. Deployment Order (Reversible & Approval-Gated)

1. Trigger `.github/workflows/deploy-staging.yml` (`workflow_dispatch`) -> requires GitHub `staging` / `production` Environment Reviewer approval.
2. Provision or update Azure infrastructure cleanly using [staging.bicep](file:///d:/Rv/IQ/CRM/infra/azure/staging.bicep).
3. **Database Pre-Backup:** Execute PostgreSQL backup drill (`infra/scripts/backup-restore-drill.sh`) before applying new migrations.
4. **Migrations (strictly `crm_migrate` role):** Execute `python manage.py migrate --noinput` using `CRM_MIGRATE_DATABASE_URL` and verify `python manage.py verify_staging_readiness --strict`.
5. **Compose Rollout (runtime `crm_app` role):** Deploy `backend`, `frontend` (Nginx edge proxy locking `/jobs/` to `403` publicly), isolated `judge0`, `superset`, and minute cron runner (`infra/scripts/run-scheduled-jobs.sh`) via [docker-compose.prod.yml](file:///d:/Rv/IQ/CRM/infra/azure/docker-compose.prod.yml).
6. **Post-Deploy Probes & Synthetic Smoke:**
   - Verify `GET /api/v1/health/` -> `200`
   - Verify `GET /api/v1/health/ready/` -> `200` (`postgresql` active, zero fallback)
   - Verify `GET /api/v1/system/deployment-readiness/` (Admin / Super Admin) -> zero failed checks (`16/16` artifacts, `10/10` views, `5` `/jobs/*` endpoints)
   - Run Playwright synthetic smoke (`phase0-smoke.spec.ts`, `phase10-analytics-privacy.spec.ts`, `phase11-staging-readiness.spec.ts`).

---

## 3. PostgreSQL Backup & Restore SLA Drill Procedure

Run monthly (and before every major release) via:
- Windows / Docker PostgreSQL: `infra/scripts/backup-restore-drill.ps1`
- Linux / Azure PostgreSQL (`PGSSLMODE=require`): `infra/scripts/backup-restore-drill.sh`

Steps executed automatically:
1. Consistent custom-format `pg_dump --format=custom --no-owner --no-acl` dump + `SHA-256` hash.
2. Restore (`pg_restore --single-transaction`) into isolated scratch database (`crm_backup_drill_tmp`).
3. Verify base table count, reporting view count (`10` `v_report_*` views), and `companies` row count parity.
4. Drop scratch DB without impacting active workloads.

---

## 4. Emergency Rollback Procedure

1. **Application Rollback (Zero-Data-Loss):**
   ```bash
   git checkout <previous-verified-release-tag>
   docker compose -f infra/azure/docker-compose.prod.yml up -d --build
   ```
2. **Migration Rollback (If Schema Change Must Be Reverted, using `crm_migrate`):**
   ```bash
   DJANGO_SETTINGS_MODULE=config.settings.prod DATABASE_URL="$CRM_MIGRATE_DATABASE_URL" \
     python manage.py migrate <app_label> <previous_migration_name>
   ```
   (For destructive schema incidents, restore the pre-deploy `pg_dump` snapshot or Azure PostgreSQL PITR snapshot into a new database and repoint Key Vault `DATABASE_URL`.)
3. **Secret Rotation / Compromise Response:**
   - Rotate `DJANGO_SECRET_KEY`, `HMAC_HASH_SECRET` / `OTP_HASH_SECRET`, `CRM_JOB_SECRET`, or `FIELD_ENCRYPTION_KEY` in Azure Key Vault, update `.env` on the Azure Linux host, and run `docker compose -f infra/azure/docker-compose.prod.yml up -d`.

---

## 5. Microsoft Marketplace Activation Gate (Partner Credentials Required)

- Until Microsoft Partner Center SaaS fulfillment credentials & signed webhook secret are supplied:
  - Keep `MARKETPLACE_MODE=mock` in Key Vault / `.env`.
  - Verify signature validation (`X-Marketplace-Signature` HMAC-SHA256) and delivery idempotency (`MarketplaceWebhookEvent.delivery_id`) via synthetic test fixtures at `/api/v1/superadmin/marketplace-events/`.
- When Marketplace Partner Center credentials arrive:
  1. Store `MARKETPLACE_WEBHOOK_SECRET` and landing URL inside Azure Key Vault.
  2. Set `MARKETPLACE_MODE=live`.
  3. Confirm `/api/v1/system/deployment-readiness/` reports `microsoft_marketplace: live` before activating production SaaS plans.
