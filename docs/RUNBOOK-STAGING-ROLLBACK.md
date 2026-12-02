# Staging Deployment, Backup/Restore & Rollback Runbook

**Environment Target:** Azure Container Apps + Azure Database for MySQL 8.0 + Azure Cache for Redis + Azure Blob Storage (`Private`) + Azure Key Vault + Isolated Judge0

---

## 1. Pre-Deployment Verification Checklist (Must Pass Before Approval)

1. Verify CI green on release candidate branch (`backend` pytest on MySQL 8 + `frontend` ESLint/TSC/Vitest/Vite build + Playwright E2E across Phases 0–11).
2. Run strict Django readiness verification with staging environment variables populated:
   ```bash
   DJANGO_SETTINGS_MODULE=config.settings.staging python manage.py check --deploy
   DJANGO_SETTINGS_MODULE=config.settings.staging python manage.py migrate --plan
   DJANGO_SETTINGS_MODULE=config.settings.staging python manage.py verify_staging_readiness --strict
   ```
3. Confirm MySQL 8 least-privilege roles provisioned using [infra/mysql/init-users.sql.example](file:///d:/Rv/IQ/CRM/infra/mysql/init-users.sql.example):
   - `crm_migrate`: schema DDL + reporting views (`v_report_job_funnel`, `v_report_source_quality`, `v_report_recruiter_performance`)
   - `crm_app`: runtime DML only (no DDL / no `SUPER`)
   - `crm_report`: read-only `SELECT` restricted exclusively to `v_report_*` anonymized views
   - `crm_backup`: read-only backup + dump execution
4. Verify secrets live exclusively inside Azure Key Vault (`AZURE_KEY_VAULT_NAME`), never committed to `.env`, Bicep files, or Git history.

---

## 2. Deployment Order (Reversible & Approval-Gated)

1. Trigger `.github/workflows/deploy-staging.yml` (`workflow_dispatch`) -> requires GitHub `staging` Environment Reviewer approval.
2. Provision or update Azure infrastructure cleanly using [infra/azure/staging.bicep](file:///d:/Rv/IQ/CRM/infra/azure/staging.bicep).
3. **Database Pre-Backup:** Take logical snapshot + run MySQL backup verification before applying new migrations.
4. **Migrations:** Execute `python manage.py migrate` using `crm_migrate` role, then verify `python manage.py verify_staging_readiness --strict`.
5. **Traffic Cutover & Workers:** Deploy `api`, `celery-worker`, `celery-beat`, isolated internal `judge0`, and `web` Container App revisions.
6. **Post-Deploy Probes & Synthetic Smoke:**
   - Verify `GET /api/v1/health/` -> `200`
   - Verify `GET /api/v1/health/ready/` -> `200` (`mysql` active, `redis` online)
   - Verify `GET /api/v1/system/deployment-readiness/` (Admin / Super Admin) -> zero failed checks
   - Run Playwright synthetic smoke (`phase0-smoke.spec.ts`, `phase10-analytics-privacy.spec.ts`, `phase11-staging-readiness.spec.ts`).

---

## 3. Backup & Restore SLA Drill Procedure

Run monthly (and before every major release) via:
- Windows / Docker MySQL: `infra/scripts/backup-restore-drill.ps1`
- Linux / Staging MySQL: `infra/scripts/backup-restore-drill.sh`

Steps executed automatically:
1. Consistent `mysqldump --single-transaction --routines --triggers` dump + `SHA-256` hash.
2. Restore into isolated scratch database (`crm_backup_drill_tmp`).
3. Verify base table count & `companies` row count parity.
4. Clean up scratch DB without impacting active workloads.

---

## 4. Emergency Rollback Procedure

1. **Application Rollback (Zero-Data-Loss):**
   ```bash
   az containerapp ingress traffic set \
     --name crmstg-api --resource-group "$AZURE_RESOURCE_GROUP" \
     --revision-weight <previous-healthy-revision>=100
   ```
   Apply identical traffic weight switch for `crmstg-web` and restart previous worker revision (`crmstg-worker`, `crmstg-beat`).
2. **Migration Rollback (If Schema Change Must Be Reverted):**
   ```bash
   DJANGO_SETTINGS_MODULE=config.settings.staging python manage.py migrate <app_label> <previous_migration_name>
   ```
   (For destructive schema incidents, restore pre-deploy MySQL snapshot into a new database and repoint Key Vault DB connection string.)
3. **Secret Rotation / Compromise Response:**
   - Rotate `DJANGO_SECRET_KEY`, `OTP_HASH_SECRET`, or `FIELD_ENCRYPTION_KEY` (dual-decrypt migration window before retiring legacy Fernet key) in Azure Key Vault, then create a new Container App revision.

---

## 5. Microsoft Marketplace Activation Gate (Partner Credentials Required)

- Until Microsoft Partner Center SaaS fulfillment credentials & signed webhook secret are supplied:
  - Keep `MARKETPLACE_MODE=mock` in Key Vault / `.env`.
  - Test signature verification (`X-Marketplace-Signature` HMAC-SHA256) and delivery idempotency (`MarketplaceWebhookEvent.delivery_id`) via synthetic test fixtures and inspect audit trail cleanly at `/api/v1/superadmin/marketplace-events/`.
- When Marketplace Partner Center credentials arrive:
  1. Store `MARKETPLACE_WEBHOOK_SECRET` and landing URL inside Azure Key Vault.
  2. Set `MARKETPLACE_MODE=live`.
  3. Confirm `/api/v1/system/deployment-readiness/` reports `microsoft_marketplace: live` before activating production SaaS plans.
