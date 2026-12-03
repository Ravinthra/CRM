# Dev-to-Production Provider Switching Guide (`ai_service`, `file_service`, Scheduler & DB)

**Last Updated:** 2026-12-03 (Phase 4 — Verified on SQLite & Docker PostgreSQL 16)  
**Authoritative References:** `AGENTS.md` §2 & §6, `Recruitment_Staffing_CRM_Requirements.docx` (Sec 3, 3B, 3C, 7.1)

---

## 1. Core Architectural Rule

Business modules (`candidates`, `jobs`, `chatbot`, `aptitude`, `interviews`, `assessments`, `hiring`, `offers`, `privacy`) **never import or invoke cloud vendor SDKs/APIs directly**. Switching between three-week **Development (Supabase / Gemini / Cloudinary)** and **Production (Microsoft Azure)** is an `.env` configuration change only.

Honest reporting rule (`apps/core/adapters.py`): adapters **never** report `live` unless all required non-placeholder environment variables exist (`_PLACEHOLDER_MARKERS` rejected). Missing credentials downgrade `effective_mode` to `mock`.

---

## 2. Shared AI & Speech Service (`ai_service`)

- **Entrypoint:** `apps.ai_gateway.service.ai_service` (`AIServiceGateway`, also exposed via `apps.core.ai_gateway.get_ai_gateway()`).
- **Provider-agnostic methods:** `read_cv`, `match`, `make_questions`, `score_answer`, `speech_to_text`, `synthesize_speech_metadata`, `embed_text`, `evaluate_resume_match`, `generate_round1_questions`, `score_round1_answer`, `evaluate_hire_confidence`, and `generate_chatbot_reply`.
- **Mandatory invariants enforced centrally:**
  - Strips protected demographic attributes (`gender`, `religion`, `caste`, `age`, `photo`, `marital_status`) prior to prompt/inference construction.
  - Wraps untrusted CV/chat text in delimiters to resist prompt injection.
  - Persists every evaluation's score, reason, evidence, `model_version`, token estimate, INR cost, and `company_id` in `AIEvaluation` (`ai_evaluations`).

| Capability | Env Switch | Development (Default) | Production (Azure) | Adapter / Mode Env Vars |
|---|---|---|---|---|
| **Text / Matching / Chat / Scanned OCR** | `AI_PROVIDER` | `gemini` (`GeminiAdapter`) | `azure_openai` (`AzureOpenAIAdapter`, `AzureDocIntelAdapter`) | Dev: `GEMINI_MODE`, `GEMINI_API_KEY`, `GEMINI_TEXT_MODEL`, `GEMINI_EMBEDDING_MODEL`<br>Prod: `AZURE_OPENAI_MODE`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`, `AZURE_DOC_INTEL_*` |
| **Voice STT & TTS (Round 1 Interview)** | `SPEECH_PROVIDER` | `gemini_audio` (`GeminiAudioAdapter`) | `azure_speech` (`AzureSpeechAdapter`) | Dev: `GEMINI_MODE`, `GEMINI_API_KEY`, `GEMINI_AUDIO_MODEL`, `GEMINI_TTS_VOICE`, `GEMINI_TTS_ALT_VOICE`<br>Prod: `AZURE_SPEECH_MODE`, `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION` |

**Switching behavior verified dynamically:** Changing `AI_PROVIDER` / `SPEECH_PROVIDER` in `.env` (or `os.environ`) takes effect without code modifications (`AIServiceGateway._adapter` and `get_speech_adapter()` resolve the active adapter dynamically).

---

## 3. Shared File Service (`file_service`)

- **Entrypoint:** `backend/apps/core/file_service.py` (`upload`, `get_url`, `verify_download_token`, `read`, `delete`), used by `apps/core/storage.py` (CVs, interview recordings, onboarding docs) and `apps/aptitude/storage.py` (proctoring evidence & ID photos).
- **Tenant & privacy guarantees:**
  - Every key/relative path is validated and scoped under `company_id` (or `crm/{company_id}/{subdir}/{record_id}/...` for Cloudinary live authenticated assets). Cross-tenant paths raise `PermissionError` or `ValidationError`.
  - When `FILE_STORAGE` mode is `mock`, files are stored locally inside private tenant directories (`get_tenant_storage_root(company_id)`) with time-limited HMAC signed download tokens (`TimestampSigner`).

| Provider Value (`FILE_STORAGE`) | Adapter Class | Mode Env Var | Required Non-Placeholder Secrets |
|---|---|---|---|
| `cloudinary` (dev default) | `CloudinaryAdapter` | `CLOUDINARY_MODE` | `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` (uses signed HTTPS `/raw/upload`, SHA-256 `signature_algorithm=sha256`, `type=authenticated`, and authenticated signed download URLs) |
| `azure_blob` (prod target) | `AzureBlobAdapter` | `AZURE_STORAGE_MODE` | `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_STORAGE_ACCOUNT_KEY`, `AZURE_STORAGE_CONTAINER` |

---

## 4. Database, Scheduler, Messaging & Code Execution Switches

| Subsystem | Development | Production (Azure) | Configuration / Artifacts |
|---|---|---|---|
| **PostgreSQL** | Supabase PostgreSQL (`DATABASE_URL` with port `6543` + `?sslmode=require&pgbouncer=true`, sets `CONN_MAX_AGE=0`, `DISABLE_SERVER_SIDE_CURSORS=True`) | Azure Database for PostgreSQL Flexible Server B1MS (`5432`, `sslmode=require`, `CONN_MAX_AGE=60`, `DB_SSL_CA` -> `sslrootcert`) | `backend/config/settings/base.py` (`parse_database_url()`), `staging.py`, `infra/postgres/init-users.sql.example` |
| **Scheduled Jobs** | Supabase `pg_cron` + `pg_net` calling `/jobs/{screening,reminders,no-show,offer-expiry,recording-cleanup}` every minute | Linux `cron` / Azure scheduler calling identical `/jobs/*` endpoints | `infra/postgres/pg_cron-jobs.sql.example`, `infra/scripts/run-scheduled-jobs.sh`, `CRM_JOB_SECRET` (`>= 32` chars, constant-time `X-CRM-Job-Secret`, fail-closed) |
| **Email** | Brevo Free Plan (`BREVO_MODE=mock` locally -> `live` with key) | Brevo (`BREVO_MODE=live`) | `BrevoEmailAdapter` (`BREVO_API_KEY`, `BREVO_SENDER_EMAIL`); portal links only (`ValueError` on OTP/password/setup codes) |
| **WhatsApp** | Inbound-first reply only (`WHATSAPP_MODE=mock` locally) | WhatsApp Business Cloud API (`WHATSAPP_MODE=live`) | `WHATSAPP_APP_SECRET` (mandatory fail-closed), `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN` |
| **Code Sandbox** | Local Docker `judge0` service (`JUDGE0_API_URL=http://127.0.0.1:2358`, `JUDGE0_MODE=mock|live`) | Judge0 container on Azure Linux VM (`8 GB` RAM target) | `docker-compose.yml`, `backend/apps/assessments/judge0.py` (DNS/IP SSRF guard active) |
| **Analytics BI** | Apache Superset (Phase 5) connected via `crm_report` to live `v_report_*` PostgreSQL views | Apache Superset on Azure Linux VM reading live Azure PG `crm_report` | `infra/postgres/init-users.sql.example`, `backend/apps/analytics/views_sql.py` |
