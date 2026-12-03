# Azure Production & Staging Deployment Guide (`DEPLOYMENT-AZURE.md`)

**Target Architecture (Updated 27 Nov 2026 Brief):**
- **Database:** Azure Database for PostgreSQL Flexible Server (`Standard_B1ms`, Burstable, `32 GB`, PostgreSQL `16`, TLS 1.2+ enforced via `require_secure_transport=ON`).
- **Application Host:** Azure Linux VM (`Standard_B2ms` / `Standard_D2s_v5`, `8 GB` RAM target, Ubuntu `24.04 LTS`) running Nginx + Vite React SPA build, Django + Gunicorn, isolated Judge0 sandbox, minute cron scheduler (`run-scheduled-jobs.sh` -> loopback `/jobs/*`), and Apache Superset (`SimpleCache` `300s`, no SQL Lab).
- **Cloud Providers (`.env` / Key Vault switch, zero app code rewrite):**
  - `AI_PROVIDER=azure_openai` (`AZURE_OPENAI_MODE=live`)
  - `SPEECH_PROVIDER=azure_speech` (`AZURE_SPEECH_MODE=live`)
  - `FILE_STORAGE=azure_blob` (`AZURE_STORAGE_MODE=live`, private `crm-private-assets` container)
  - `BREVO_MODE=live` (portal links only; never OTPs or passwords)
  - `WHATSAPP_MODE=live` (inbound-first replies only; HMAC `X-Hub-Signature-256` verified)
  - `SUPERSET_MODE=live` (reading strictly from PostgreSQL `crm_report` views)

> [!WARNING]
> **Cost & Regional Quota Notice:** Provisioning Azure resources consumes subscription credits/charges. Before running `az deployment group create`, verify B1ms PostgreSQL and VM/OpenAI SKU availability in your target region and obtain explicit budget/deployment approval:
> ```bash
> az postgres flexible-server list-skus --location centralindia --output table
> az vm list-skus --location centralindia --size Standard_B2ms --output table
> ```
> Never silently substitute database or compute SKUs without updating architecture docs and obtaining approval.

---

## 1. Azure Resources Provisioned (`infra/azure/staging.bicep`)

| Resource | Specification | Notes |
|---|---|---|
| `postgresServer` (`Microsoft.DBforPostgreSQL/flexibleServers`) | `Standard_B1ms` (`Burstable`), `32 GB`, PostgreSQL `16`, `7d` backup | TLS enforced (`require_secure_transport=ON`); firewall locked to VM static IP (`allow-app-linux-vm`). |
| `linuxVm` (`Microsoft.Compute/virtualMachines`) | `Standard_B2ms` (`8 GB` RAM), Ubuntu `24.04 LTS`, `64 GB` SSD | SSH key only (`disablePasswordAuthentication=true`); UFW/NSG allows `80/443` + restricted `adminSshSourceCidr`. |
| `storageAccount` (`Microsoft.Storage/storageAccounts`) | `Standard_LRS`, `TLS1_2`, HTTPS only, private `crm-private-assets` | `allowBlobPublicAccess=false`; Managed Identity RBAC (`StorageBlobDataContributor`). |
| `keyVault` (`Microsoft.KeyVault/vaults`) | Standard SKU, RBAC auth, soft delete + purge protection | Stores DB password, `DJANGO_SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `HMAC_HASH_SECRET`, `CRM_JOB_SECRET`, `JUDGE0_AUTH_TOKEN`, `SUPERSET_SECRET_KEY`, AI keys. |
| `azureOpenAiAccount` / `azureSpeechAccount` | Optional (`deployCognitiveServices=true`) | Supports deploying Cognitive Services when Azure OpenAI quota is approved, or supplying existing endpoint/key. |
| `logAnalytics` + `appInsights` | `PerGB2018` (`30d` retention) + Web App Insights | Application telemetry without PII logging. |

---

## 2. Least-Privilege PostgreSQL Roles (Critical Separation)

Never use `crm_admin` as the running web application database user. Provision the 5 least-privilege roles documented in [init-users.sql.example](file:///d:/Rv/IQ/CRM/infra/postgres/init-users.sql.example):

1. **`crm_migrate`**: Used **only** during CI/CD release migration steps before app rollout (`CREATE`/`ALTER`/`DROP`/view creation for `v_report_*`).
2. **`crm_app`**: Used by Gunicorn runtime (`SELECT`, `INSERT`, `UPDATE`, `DELETE` only — zero `CREATE`, `ALTER`, `DROP`, `GRANT`).
3. **`crm_report`**: Used exclusively by Apache Superset (`SELECT` strictly on anonymized `public.v_report_*` views; `42501` denied on all base PII tables).
4. **`crm_backup`**: Used by logical `pg_dump` backup drills ([backup-restore-drill.sh](file:///d:/Rv/IQ/CRM/infra/scripts/backup-restore-drill.sh)).

---

## 3. Initial Server Bootstrap & HTTPS (Mandatory for Passkeys)

`@simplewebauthn/browser` and `py_webauthn` require HTTPS in non-localhost environments.

1. Deploy `infra/azure/staging.bicep` with real SSH key CIDR and Key Vault parameters via manual-approval GitHub Actions (`.github/workflows/deploy-staging.yml`) or CLI.
2. Point DNS `A` record of your domain (`ALLOWED_HOST_NAME`) to output `vmPublicIp`.
3. Issue TLS certificate into `/etc/letsencrypt` and configure Nginx `443 ssl` in [nginx.prod.conf](file:///d:/Rv/IQ/CRM/infra/azure/nginx.prod.conf) so `X-Forwarded-Proto: https` reaches Django (`SECURE_PROXY_SSL_HEADER`) and WebAuthn `WEBAUTHN_RP_ID` / `WEBAUTHN_ALLOWED_ORIGINS` match cleanly.
4. Confirm Nginx keeps `location ^~ /jobs/ { return 403; }` active so external requests never reach scheduled job endpoints.

---

## 4. Scheduler Configuration (`/jobs/*`)

- **Default (Linux Host Cron on VM):** Add `/etc/cron.d/crm-jobs`:
  ```cron
  * * * * * root CRM_API_BASE_URL=http://127.0.0.1:8000 CRM_JOB_SECRET=<from-env> /opt/crm/infra/scripts/run-scheduled-jobs.sh >> /var/log/crm/jobs.log 2>&1
  ```
- **Optional (`pg_cron` inside Azure PostgreSQL):** If `enablePgCron=true` and `pg_cron`/`pg_net` are enabled on your Flexible Server instance, apply [pg_cron-jobs.sql.example](file:///d:/Rv/IQ/CRM/infra/postgres/pg_cron-jobs.sql.example); per-minute `X-Idempotency-Key` guards prevent duplicate execution.

---

## 5. Production Environment Switch Checklist

Populate `.env` on the VM strictly from Azure Key Vault secrets (never commit `.env`):
- `DJANGO_SETTINGS_MODULE=config.settings.prod`
- `DATABASE_URL=postgresql://crm_app:<password>@<postgresHostFqdn>:5432/crm_db?sslmode=require`
- `AI_PROVIDER=azure_openai`, `AZURE_OPENAI_MODE=live`
- `SPEECH_PROVIDER=azure_speech`, `AZURE_SPEECH_MODE=live`
- `FILE_STORAGE=azure_blob`, `AZURE_STORAGE_MODE=live`, `AZURE_STORAGE_CONTAINER=crm-private-assets`
- `JUDGE0_MODE=live`, `JUDGE0_API_URL=http://judge0:2358`
- `SUPERSET_MODE=live`, `SUPERSET_CRM_REPORT_SQLALCHEMY_URI=postgresql+psycopg2://crm_report:<password>@<postgresHostFqdn>:5432/crm_db?sslmode=require`

Then start the stack with:
```bash
docker compose -f infra/azure/docker-compose.prod.yml up -d --build
```
Verify `GET /api/v1/health/`, `GET /api/v1/health/ready/`, and Admin `verify_staging_readiness --strict`. See [RUNBOOK-STAGING-ROLLBACK.md](file:///d:/Rv/IQ/CRM/docs/RUNBOOK-STAGING-ROLLBACK.md) for backup drills and rollback commands.
