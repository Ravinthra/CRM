# Recruitment & Staffing CRM — Repository Audit Report

**Repository:** [Ravinthra/CRM](https://github.com/Ravinthra/CRM)  
**Audited branch:** `main`  
**Audited commit:** `fe2d53a0e91f4ac0a279c2087460127d150d1d7a`  
**Audit date:** 2 December 2026  
**Scope:** Static source review of repository tree, backend, frontend, configuration, deployment infrastructure, documentation and GitHub Actions. CI evidence reviewed for feature branch `feature/phase-11-staging-readiness` at `7eed66087d2dcb76fc16a134147db39df3d03328`.  
**Important limitation:** The GitHub connector provided source and workflow logs, but did not provide a runnable checkout in this environment. I did not execute the application, run the complete test suite locally, inspect live Azure resources, validate external credentials, or conduct a dynamic penetration test. Findings below distinguish source-confirmed defects from operational verification gaps.

---

## 1. Executive summary

The repository has a substantial, well-organized implementation: 324 tracked files on `main`, including 203 backend files, 101 frontend files, 38 test-related files and 32 migration files. It contains Django domain apps, React/TypeScript pages, Docker Compose, Azure Bicep, security documentation, traceability documentation and CI workflows.

**Overall assessment: NOT READY for production release.** The project has good architectural foundations, but several high-impact gaps require remediation before real candidate data or production integrations are enabled.

### Highest-priority findings

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| CRM-001 | Critical | Candidate/client portal OTP is emailed as plaintext; OTP is also passed in metadata. This conflicts with the project brief's explicit no-email-OTP rule. | `backend/apps/accounts/services.py` around OTP dispatch; `backend/apps/offers/services.py:381-393` |
| CRM-002 | High | Mock messaging captures full recipient, body and metadata in process memory and optionally writes mock mailbox JSON. Sensitive OTP values therefore persist in test/dev artifacts. | `backend/apps/core/messaging.py:81-95` |
| CRM-003 | High | CI MySQL runtime account cannot create the Django test database. Latest Phase 11 CI run fails at pytest setup: 7 passed, 47 errors. | CI run 17, job log; `infra/mysql/init-users.sql.example` |
| CRM-004 | High | Azure Bicep provisions MySQL Flexible Server, whereas the original brief's production table specifies Azure Database for PostgreSQL Flexible Server. The implementation and approved target architecture diverge. | `infra/azure/staging.bicep:124-152`; repository settings and README |
| CRM-005 | High | Judge0 URL validation is incomplete for SSRF: it checks literal metadata/link-local addresses but does not resolve DNS names or reject all private/loopback/reserved address ranges. | `backend/apps/assessments/judge0.py:52-70` |
| CRM-006 | High | Local Docker Compose contains fallback database credentials in the committed file. Anyone running the stack with defaults uses predictable credentials. | `docker-compose.yml` MySQL environment section |
| CRM-007 | Medium | Feature branches are ahead of `main`; `main` is the branch audited but later phase work and the latest CI failure are on feature branches. A complete branch-integrated product cannot be inferred from `main` alone. | Branch list / commit refs |
| CRM-008 | Medium | Frontend JWTs are kept in `sessionStorage`; this is accessible to JavaScript and increases token theft impact if an XSS flaw is introduced. | `frontend/src/lib/api.ts` |
| CRM-009 | Medium | User-controlled `X-Forwarded-For` is trusted as the audit IP without an explicit trusted-proxy parsing contract. | `backend/apps/tenants/services.py:25-30`; `backend/apps/offers/services.py:51-57` |
| CRM-010 | Medium | Integration adapter marks an integration as live if required environment variables are present; this does not verify connectivity, scope, service health or that a test request works. | `backend/apps/core/adapters.py` |

---

## 2. Repository and architecture inventory

### 2.1 Repository state

- Default branch: `main`
- Audited `main` commit: `fe2d53a0e91f4ac0a279c2087460127d150d1d7a`
- Latest listed feature branch at audit time: `feature/phase-11-staging-readiness`
- CI run 17 was triggered on that feature branch, not on the audited `main` commit.
- The repository contains a PR for Phase 4 chatbot messaging; no evidence from that PR alone establishes the integration of all branches into `main`.

### 2.2 Stack found in repository

| Layer | Observed implementation |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 3, Axios, React Router, Recharts, Monaco, Motion |
| Backend | Django 5.2, Django REST Framework, Simple JWT, drf-spectacular |
| Database | MySQL 8 (current repository implementation) |
| Async | Celery, Redis, django-celery-beat |
| AI | Shared AI Gateway with Azure OpenAI adapter; mock mode supported |
| Assessments | Monaco frontend and Judge0 HTTP integration / mock adapter |
| Files | Private local storage adapter and Azure Blob adapter foundation |
| Deployment | Docker Compose, Dockerfiles, Azure Bicep, GitHub Actions |
| Tests | Pytest backend; Vitest and Playwright frontend |

### 2.3 Positive engineering observations

1. Domain separation is clear: accounts, tenants, RBAC, candidates, jobs, chatbot, aptitude, interviews, assessments, offers, hiring, analytics and privacy.
2. Django settings are split into base/local/test/staging/prod modules.
3. The backend defaults to authenticated DRF requests and applies global throttling.
4. There is a single AI gateway and persistent AI evaluation model for evidence, reason and model version.
5. Tenant-aware permission classes distinguish staff, client, candidate and platform super-admin portals.
6. Sensitive phone/PII cryptography helpers exist.
7. CV upload validates extension, content signature and file size.
8. Candidate code is sent to Judge0 rather than being executed in Django.
9. A configurable recording-retention service and candidate export/deletion endpoints exist.
10. CI runs backend lint, Django checks, OpenAPI validation, pytest, frontend lint, unit tests, typecheck and build.

These are useful foundations, but static presence does not establish that every end-to-end workflow is production-ready.

---

## 3. Detailed findings

### CRM-001 — Plaintext OTP sent by email

**Severity:** Critical  
**Category:** Authentication / security / requirement violation  
**Files:**
- `backend/apps/accounts/services.py`
- `backend/apps/offers/services.py`
- `backend/apps/core/messaging.py`

**Evidence**

The client/candidate OTP service:
- Generates a six-digit OTP.
- Stores an HMAC digest in the database.
- Sends the actual code in the email body.
- Includes the OTP in the message metadata.

The offer acceptance service repeats this pattern: its email body includes the OTP and metadata includes `{"otp": otp_code, ...}`.

**Why this matters**

The project brief explicitly says no OTP is ever sent by SMS, email or WhatsApp; emails must contain only portal links. A hashed database value does not make the overall flow compliant if the raw OTP is delivered by email or retained in message metadata. This directly contradicts the supplied product requirement.

**Required remediation**

1. Remove email OTP login and offer acceptance flows.
2. Implement the specified password + passkey flows for staff, candidates and clients.
3. Use authenticator app backup where specified.
4. Use email only for links to the authenticated portal; never include login codes, passwords or bearer tokens in the link.
5. Replace offer OTP acceptance with passkey confirmation and capture acceptance time/device/IP as specified.
6. Remove OTP values from metadata, mock outboxes, logs and test fixtures.
7. Add regression tests proving email and WhatsApp payloads never contain OTP values.

**Acceptance criteria**

- Automated tests inspect outbound message body, subject, metadata and persisted message logs.
- No one-time verification code is sent by email, SMS or WhatsApp.
- Candidate and client login use the intended passkey/password experience.
- Offer acceptance requires the candidate's passkey.

---

### CRM-002 — Mock message capture retains sensitive content

**Severity:** High  
**Category:** PII / secrets / test-data leakage  
**File:** `backend/apps/core/messaging.py`

**Evidence**

When a message is mocked and debug/testing mode is active, `TEST_OUTBOX` retains:
- Company ID
- Recipient address
- Full subject
- Full body
- Full metadata

The optional mock mailbox writes the body and metadata to a JSON file. Since OTP dispatch currently places the code in body and metadata, this creates another place where the plaintext code is copied.

**Required remediation**

1. Never capture raw OTP or credentials in test outboxes.
2. Add a central sensitive-field redactor before any message capture or persistence.
3. Mask recipient addresses and phone numbers in test captures unless a test explicitly requires a controlled synthetic fixture.
4. Ensure mailbox artifacts are outside the repository and are deleted by test teardown.
5. Add tests that fail if keys such as `otp`, `password`, `access_token`, `refresh_token`, `authorization` or secret values appear in captured payloads.

**Acceptance criteria**

A test message capture contains no secret value and a test can assert that redaction is applied to nested metadata as well as message body.

---

### CRM-003 — Backend CI tests cannot create the test database

**Severity:** High  
**Category:** CI / database permissions  
**Evidence:**
- Workflow: `.github/workflows/ci.yml`
- SQL user setup: `infra/mysql/init-users.sql.example`
- Latest reviewed run: [CI run 17](https://github.com/Ravinthra/CRM/actions/runs/46827624287)

**Observed CI results on 2 December 2026**

| CI job / step | Result |
|---|---|
| Frontend dependency install | Pass |
| Frontend lint | Pass |
| Frontend unit tests | Pass |
| Frontend typecheck and production build | Pass |
| Backend dependency install | Pass |
| Ruff lint | Pass |
| Django system check | Pass |
| Migration check | Pass |
| OpenAPI schema validation | Pass |
| Synthetic-data check | Pass |
| Backend pytest | Fail |

Pytest summary: **7 passed, 47 errors**. The repeated setup failure is:

`django.db.utils.OperationalError: (1044, "Access denied for user 'crm_app'@'%' to database 'test_crm_db'")`

Django's test runner tries to create `test_crm_db`. The `crm_app` account is granted DML rights on `crm_db`, not create rights on `test_%`. The SQL example grants test database permissions to `crm_migrate`, but CI connects using `crm_app`.

**Required remediation**

Preferred approach:
1. Create a dedicated CI database account with only the privileges needed to create/drop the isolated test schema.
2. Use it only for CI tests.
3. Keep the runtime account `crm_app` DML-only.
4. Do not solve this by granting broad schema privileges to the production runtime account.
5. Alternatively, configure CI to use the dedicated migration/test account for test database creation and retain the runtime account for application execution.

Add a CI assertion that confirms the test DB can be created before running the test suite.

**Acceptance criteria**

- All backend pytest tests execute against MySQL 8.
- No test setup errors.
- Runtime database user remains least-privilege.
- CI reports actual test results rather than a mass of database bootstrap errors.

---

### CRM-004 — Azure database engine conflicts with the original project brief

**Severity:** High  
**Category:** Architecture / deployment / data migration  
**Files:**
- `infra/azure/staging.bicep`
- `backend/config/settings/base.py`
- `README.md`
- Original project brief, Section 3 and 3B

**Evidence**

The repository currently configures Django for MySQL 8 and provisions `Microsoft.DBforMySQL/flexibleServers` in Azure Bicep. The original project brief specified Supabase PostgreSQL for development and Azure Database for PostgreSQL Flexible Server for production, with the intention that deployment changes only the database connection string.

**Why this matters**

This is an architectural change, not simply a connection-string difference. MySQL and PostgreSQL have different SQL behavior, field types, indexes, JSON behavior, migrations and operational constraints. A MySQL-only CI suite cannot validate PostgreSQL portability.

**Required remediation**

The project owner must formally choose one of these paths:

- **Path A — Follow the original brief:** PostgreSQL in development and Azure production, with PostgreSQL CI and migrations.
- **Path B — Approve the architecture change:** Update the approved project brief, database ADRs, data model compatibility plan, deployment design and acceptance tests to MySQL.

Do not describe the application as a one-day database switch until the selected database target has been verified with the full test suite.

**Acceptance criteria**

- Approved architecture decision is recorded.
- Local, CI, staging and production database engines match the decision.
- Migration and reporting tests run on the target engine.
- Backup/restore is tested on the target engine.

---

### CRM-005 — Judge0 endpoint validation is incomplete against SSRF

**Severity:** High  
**Category:** Server-side request forgery / infrastructure trust boundary  
**File:** `backend/apps/assessments/judge0.py:52-70`

**Evidence**

The endpoint validator rejects:
- Non-HTTP(S) schemes
- Embedded URL credentials
- Two explicit metadata hostnames
- Literal link-local and multicast IP addresses

It does not resolve hostnames and verify the resulting IP addresses. It does not explicitly reject loopback, RFC1918/private, unspecified or reserved IP ranges. The HTTP client uses `urllib.request.urlopen`, which follows redirects by default.

**Why this matters**

A configured hostname can resolve to an internal or metadata address, and a permitted URL may redirect to an internal destination. This weakens the Judge0 trust boundary.

**Required remediation**

1. Prefer a fixed allowlisted Judge0 hostname or private service identity.
2. Resolve A and AAAA records and reject loopback, private, link-local, multicast, reserved and unspecified addresses.
3. Protect against DNS rebinding by validating the address actually used for the connection.
4. Disable redirects or validate every redirect destination.
5. Require HTTPS outside local development.
6. Keep Judge0 on a private network and block outbound access to cloud metadata endpoints at the network layer.
7. Add tests for loopback, private IPv4, IPv6 local ranges, metadata endpoints, DNS-to-private resolution and redirects.

**Acceptance criteria**

An endpoint cannot reach a host outside the approved Judge0 service, even through DNS changes or HTTP redirects.

---

### CRM-006 — Docker Compose has committed default credentials

**Severity:** High  
**Category:** Secret management / developer environment  
**File:** `docker-compose.yml`

**Evidence**

The MySQL service contains default fallback values for the application password and root password. These defaults are committed to source control and are used if environment variables are omitted.

**Why this matters**

The credentials are predictable and may be reused accidentally outside an isolated local environment. Developers may also mistake a stack that starts with defaults for a correctly configured environment.

**Required remediation**

1. Remove literal fallback passwords.
2. Require explicit environment variables or a local untracked `.env`.
3. Fail early if required local secrets are missing.
4. Use separate local, CI and production credentials.
5. Keep MySQL and Redis ports bound to loopback for local-only use unless external access is required.
6. Add a startup preflight check.

**Acceptance criteria**

A clean setup without a local secret file fails with a clear instruction instead of silently starting with known credentials.

---

### CRM-007 — Feature branch integration status is not equivalent to main

**Severity:** Medium  
**Category:** Release management / source-of-truth clarity

**Evidence**

The repository has phase branches from Phase 0 to Phase 11. The audited `main` commit is `fe2d53a...`, while the latest CI run 17 is for `feature/phase-11-staging-readiness` at `7eed660...`.

**Why this matters**

The latest feature-branch CI result cannot be represented as the current `main` build result. Likewise, README claims for all phases should not be treated as proof that all feature branches are merged or released.

**Required remediation**

1. Establish a release integration branch such as `develop`.
2. Merge phase branches only via reviewed PRs.
3. Require green CI on the PR head.
4. Create a release tag only after end-to-end acceptance tests pass.
5. Keep the report and deployment manifest pinned to a commit SHA.
6. Update README phase status based on merged code and test evidence, not branch existence.

**Acceptance criteria**

A release candidate is built from one known SHA, with all included PRs reviewed and required checks green.

---

### CRM-008 — Browser tokens are stored in sessionStorage

**Severity:** Medium  
**Category:** Frontend authentication / XSS impact  
**File:** `frontend/src/lib/api.ts`

**Evidence**

The API client stores access and refresh JWTs in `window.sessionStorage`.

**Why this matters**

Session storage is readable by same-origin JavaScript. A successful XSS can extract tokens for the duration of the session.

**Required remediation**

1. Evaluate an HttpOnly, Secure, SameSite cookie-based session or refresh-token design.
2. Keep access tokens short-lived and rotate refresh tokens.
3. Add refresh token reuse detection and revocation.
4. Ensure CSP and output encoding reduce XSS risk.
5. Avoid storing tokens in local/session storage where an HttpOnly design is feasible.
6. Keep CSRF protections when switching to cookies.

**Acceptance criteria**

A documented threat model explains token storage, rotation, revocation, CSRF and XSS defenses; automated tests cover refresh/replay behavior.

---

### CRM-009 — Forwarded client IP is trusted without a visible proxy trust boundary

**Severity:** Medium  
**Category:** Audit integrity / spoofable metadata  
**Files:**
- `backend/apps/tenants/services.py:25-30`
- `backend/apps/offers/services.py:51-57`

**Evidence**

Both helpers select the first value from `HTTP_X_FORWARDED_FOR` whenever the header is present, without checking whether the request came from a trusted proxy.

**Why this matters**

A client may be able to supply a spoofed forwarded IP if the edge proxy does not strip/overwrite the header. Audit records and offer acceptance evidence could be inaccurate.

**Required remediation**

1. Configure trusted reverse proxies to overwrite forwarded headers.
2. Parse forwarded addresses only when the direct peer is trusted.
3. Use the framework's trusted-proxy configuration or a centralized, tested helper.
4. Record both the verified client address and proxy chain where appropriate.
5. Add tests for spoofed client-supplied XFF values.

**Acceptance criteria**

Untrusted headers cannot control the IP stored in security audit or acceptance records.

---

### CRM-010 — Integration readiness can overstate real operational availability

**Severity:** Medium  
**Category:** Integration health / production readiness  
**File:** `backend/apps/core/adapters.py`

**Evidence**

The adapter registry determines effective live mode primarily from mode configuration plus required environment variables being nonempty and not matching a limited list of placeholder markers.

**Why this matters**

A key can be present but invalid, expired, missing permissions, pointed to the wrong resource, or unable to reach the service. An integration may therefore report `live` even when actual operations fail.

**Required remediation**

1. Separate credential presence from connectivity health.
2. Add bounded health checks for each provider.
3. Validate deployment/model/resource identifiers and required scopes.
4. Expose `configured_mode`, `credential_validation`, `connectivity_status` and `last_success_at` separately.
5. Never make a health endpoint perform expensive or mutating provider calls.
6. Add degraded-state integration tests.

**Acceptance criteria**

The UI never reports a provider as operational solely because environment variables exist.

---

### CRM-011 — Azure deployment target and naming require reconciliation

**Severity:** Medium  
**Category:** Infrastructure / operational readiness  
**File:** `infra/azure/staging.bicep:124-152`

**Evidence**

The Bicep file explicitly creates Azure Database for MySQL Flexible Server with a Burstable SKU and 32 GB storage. This must be reconciled with the original brief's PostgreSQL requirement and any previously approved Azure sizing or budget constraints.

**Required remediation**

- Confirm target database engine and approved SKU.
- Document backups, geo-redundancy, restore objectives and retention.
- Validate network isolation, private endpoints/firewall rules, TLS and admin separation.
- Run an infrastructure deployment validation and staging smoke test.
- Confirm the Bicep stack has no public exposure that violates the intended trust boundary.

**Acceptance criteria**

A reviewed deployment plan matches approved architecture and includes backup/restore evidence.

---

## 4. Requirements and implementation alignment

This is a source/documentation comparison, not an assertion that unexecuted features work.

| Requirement area | Repository evidence | Audit assessment |
|---|---|---|
| Staff authentication | Password + JWT flow; passkey dependencies/target described in project brief but README describes JWT staff login | **Mismatch:** project brief requires passkeys for staff; verify and complete passkey implementation |
| Candidate/client authentication | Email OTP endpoints and services | **Non-compliant:** explicitly conflicts with no-email-OTP project rule |
| Tenant separation | Company-scoped models, portal scopes, RBAC services and isolation tests described | Strong foundation; must execute full negative test suite |
| AI fairness | Shared gateway strips protected attributes and stores score/evidence metadata | Promising; require adversarial prompt injection and bias validation |
| Candidate timeline | Candidate APIs/pages and traceability claim | Verify complete stage/recording/decision coverage in E2E |
| Aptitude proctoring | Permission gates, strike services and evidence storage | Verify browser media lifecycle, evidence access and fair human review |
| Round 1 AI interview | Interview module and consented recording architecture | External speech integration is described as mock locally; live integration remains unverified |
| Round 2 coding | Monaco + Judge0 integration | SSRF hardening gap; mock evaluator is not real test-case execution |
| Client portal | Separate portal boundary and sharing workflow | Verify all direct object IDs and exports against cross-tenant access |
| Offers and onboarding | Offer workflow, encrypted CTC helper and document upload | Offer OTP is non-compliant; replace with passkey acceptance |
| Analytics | Analytics module, SQL views, exports and dashboards | Verify report views enforce the data analyst's permitted fields and company filters |
| Retention and candidate rights | Celery retention task, export and deletion APIs | Verify deletion covers every storage backend and all linked copies |
| Azure production | Bicep and staging workflow | Not production-verified; no live deployment evidence reviewed |

---

## 5. Frontend audit

### Strengths

- React 19 + TypeScript + Vite.
- Shared API client and centralized authentication context.
- Portal-specific route wrappers.
- Shared staff layout and reusable UI components.
- Responsive design checks exist for 1440, 768 and 390 pixel widths in the Phase 0 readiness smoke test.
- CI successfully ran ESLint, Vitest, TypeScript build and Vite production build in the latest reviewed feature branch run.

### Gaps / verification required

1. **Token storage:** sessionStorage increases the impact of XSS.
2. **E2E browser matrix:** `frontend/playwright.config.ts` configures only a Chromium desktop project; mobile/tablet checks are individual viewport tests, not a multi-browser matrix.
3. **Page coverage:** the tree contains many pages, but the existence of a page or component test does not prove every CRUD path and authorization boundary is covered.
4. **Accessibility:** no completed WCAG audit evidence was established in this static review.
5. **Error states:** verify all data pages handle 401/403/404/409/429/5xx, expired sessions, offline states, empty states and file-upload failures consistently.
6. **Visual QA:** run real screenshots across all portals and critical flows at desktop/tablet/mobile widths.

### Recommended frontend test matrix

| Test group | Required coverage |
|---|---|
| Route guard | Direct URL navigation for each portal and role |
| API handling | Expired token, refresh failure, 403, 404, rate limit, server error |
| Forms | Validation, duplicate submit, server rejection, loading state |
| Tables | Search, sort, pagination, filters, export and empty state |
| Uploads | CV, ID documents, onboarding docs, invalid file and oversize file |
| Media | Camera/mic denial, screen-share stop, recording consent, playback access |
| Responsive | 390px, 768px, 1024px, 1440px |
| Accessibility | Keyboard navigation, labels, focus order, contrast, reduced motion |
| Security | XSS payloads, DOM injection, token leakage, untrusted download links |

---

## 6. Backend, data and security review

### 6.1 Authentication and authorization

**Good:** global authenticated DRF default, portal-specific permission classes, JWT refresh rotation/blacklisting and dynamic DB-driven RBAC.

**Must fix/verify:**
- Replace email OTP with the passkey/password experience required by the product brief.
- Review every endpoint for object-level authorization, not just view-level role checks.
- Ensure tenant filtering applies to list, detail, update, delete, exports, background jobs and storage downloads.
- Verify super-admin cannot accidentally inherit tenant permissions and vice versa.
- Confirm refresh tokens are rotated and blacklisted after logout and reuse.

### 6.2 Multi-tenancy

The design consistently uses `company_id` and the RBAC layer resolves role scopes. The most important remaining proof is exhaustive runtime isolation.

Add or retain negative tests for:
- Tenant A requesting Tenant B's object ID.
- Tenant A downloading Tenant B's CV or recording.
- Client viewing a candidate not explicitly shared with that client.
- Interviewer reading another interviewer's assigned candidate.
- Background job processing a cross-company payload.
- Export/report filter tampering.
- Guessing UUIDs and signed download tokens.

### 6.3 Files and candidate PII

The CV storage helper validates file extension, binary signature and a 10 MB limit, and stores files under a tenant-specific path. This is a good baseline.

Still verify:
- Malware scanning or a documented compensating control.
- Archive bomb and oversized decompression protection for DOCX parsing.
- Strict private storage and signed-download authorization.
- No public container or permanent blob URL.
- MIME sniffing and safe download headers.
- Onboarding document magic-byte validation, not only file extension/MIME.
- Key rotation and recovery for encrypted fields.
- Deletion from backups, replicated storage and derived AI data according to retention policy.

### 6.4 AI and fairness

The shared AI gateway is a positive design choice. However:
- Prompt-injection filtering by regex is not a complete security boundary.
- Sanitization must not remove legitimate CV text or distort candidate evidence.
- Every result should retain source evidence, model/version, prompt version and a human override reason.
- Model output must be schema validated and treated as untrusted.
- The system must not autonomously reject a candidate based solely on AI or proctoring flags.
- Run fairness evaluations across language, education and career-gap variations using synthetic data.

### 6.5 Coding sandbox

Judge0 is the correct architectural direction for untrusted candidate code. The mock evaluator must be clearly labelled as mock and must never be represented as a real code execution/test-case result. Fix the endpoint SSRF controls before allowing a live Judge0 endpoint.

### 6.6 Privacy and audit

The repository has retention, candidate export/deletion and audit services. Verify:
- Recording playback/download is audited.
- User and proxy IP attribution is trustworthy.
- Deletion is idempotent and covers storage objects and related rows.
- Retention failures are retried and surfaced.
- Candidate export contains all required personal-data categories and excludes another candidate's information.
- Consent is versioned, withdrawable and enforced before recording.

---

## 7. CI/CD and release assessment

### Latest reviewed CI run

[CRM Baseline CI — run 17](https://github.com/Ravinthra/CRM/actions/runs/46827624287)

**Branch:** `feature/phase-11-staging-readiness`  
**Commit:** `7eed66087d2dcb76fc16a134147db39df3d03328`

Frontend job: **Passed**. Backend job: **Failed** at pytest database setup.

### CI improvements

1. Introduce a dedicated test database identity and test-schema grants.
2. Keep the application runtime account DML-only.
3. Add a job to check migrations against a clean database.
4. Run backend tests on the database engine selected for production.
5. Add Playwright smoke tests to PR CI, not only the manual staging workflow.
6. Upload test reports, coverage and Playwright traces as artifacts.
7. Add dependency and secret scanning (Dependabot/Renovate, CodeQL or equivalent, secret scanning).
8. Pin GitHub Actions to commit SHAs under a documented update process.
9. Protect release branches and require PR review and required status checks.
10. Require an explicit staging deployment approval and a rollback test.

### Staging workflow note

The staging workflow is manually dispatched and requires an Azure environment plus OIDC/secrets. That is a useful gate. However, the inspected validation job builds Docker images; the deployment and post-deploy tests were not evidenced as successfully completed in this audit.

---

## 8. Prioritized remediation roadmap

### P0 — Fix before any real candidate/client use

- [ ] Remove email OTP from candidate/client login.
- [ ] Replace offer email OTP acceptance with passkey confirmation.
- [ ] Redact OTP and sensitive values from mock/test message capture.
- [ ] Fix CI test database account permissions using a dedicated CI identity.
- [ ] Remove committed default passwords from Docker Compose.
- [ ] Decide PostgreSQL vs MySQL and align implementation, requirements and deployment.

### P1 — Fix before production staging sign-off

- [ ] Harden Judge0 endpoint validation against DNS and redirect SSRF.
- [ ] Verify every API's object-level tenant and role enforcement.
- [ ] Verify private file download authorization and document upload validation.
- [ ] Implement/verify key rotation and secret management.
- [ ] Correct trusted proxy handling for audit IP and offer acceptance records.
- [ ] Run complete backend suite on the chosen production database.
- [ ] Run Playwright across all critical portal workflows and phone/tablet layouts.
- [ ] Verify retention, export and deletion on the actual storage backend.

### P2 — Improve quality and operations

- [ ] Move browser tokens to a hardened HttpOnly cookie-based design where feasible.
- [ ] Add provider connectivity checks, not just credential-presence checks.
- [ ] Add a real browser/device test matrix.
- [ ] Add accessibility checks and keyboard-only tests.
- [ ] Add dependency, container and IaC security scanning.
- [ ] Add monitoring/alerting for failed Celery tasks, integration outages and retention failures.
- [ ] Complete backup/restore and disaster-recovery drills.
- [ ] Add a release manifest recording commit SHA, database migration version and integration modes.

---

## 9. Evidence and verification status

| Verification | Status |
|---|---|
| Repository tree and main branch SHA inspected | Completed |
| Backend configuration and dependency manifest inspected | Completed |
| Frontend package manifest and key auth/API files inspected | Completed |
| Docker Compose and Azure Bicep inspected | Completed |
| Security, traceability and README documentation inspected | Completed |
| Latest feature-branch CI run and failing job logs inspected | Completed |
| Full backend tests run locally by auditor | Not run |
| Full Playwright suite run by auditor | Not run |
| Live database permissions inspected | Not run |
| Azure resources and network rules inspected | Not run |
| Live provider integrations tested | Not run |
| Dynamic penetration test / OWASP ASVS assessment | Not run |
| All phase branches merged and released from main | Not established |

---

## 10. Final verdict

The CRM has a good modular foundation and many thoughtful security controls. The frontend pipeline is currently green on the latest reviewed feature-branch run, and backend lint, Django checks and OpenAPI validation also pass. However, the backend test suite is blocked by a database privilege mismatch, and the OTP implementation directly contradicts the documented authentication policy. The current Azure database engine also differs from the original PostgreSQL deployment requirement.

**Do not treat this repository as production-ready yet.** Resolve all P0 issues, rerun the complete CI pipeline, execute the critical candidate-to-hire workflow, and complete a staging security review before importing real candidate data or enabling live integrations.

---

## Appendix A — Key files reviewed

- `README.md`
- `.env.example`
- `.gitignore`
- `.github/workflows/ci.yml`
- `.github/workflows/deploy-staging.yml`
- `docker-compose.yml`
- `backend/requirements.txt`
- `backend/pyproject.toml`
- `backend/config/settings/base.py`
- `backend/config/settings/local.py`
- `backend/config/settings/test.py`
- `backend/config/settings/staging.py`
- `backend/config/settings/prod.py`
- `backend/apps/accounts/views.py`
- `backend/apps/accounts/services.py`
- `backend/apps/core/messaging.py`
- `backend/apps/core/adapters.py`
- `backend/apps/core/crypto.py`
- `backend/apps/core/storage.py`
- `backend/apps/rbac/permissions.py`
- `backend/apps/rbac/services.py`
- `backend/apps/tenants/services.py`
- `backend/apps/assessments/judge0.py`
- `backend/apps/offers/services.py`
- `backend/apps/privacy/services.py`
- `backend/apps/privacy/views.py`
- `frontend/package.json`
- `frontend/src/lib/api.ts`
- `frontend/src/lib/auth.tsx`
- `frontend/src/App.tsx`
- `frontend/playwright.config.ts`
- `frontend/e2e/phase0-smoke.spec.ts`
- `infra/mysql/init-users.sql.example`
- `infra/azure/staging.bicep`
- `docs/SECURITY.md`
- `docs/requirements-traceability.md`

**Report generated from source review on 2 December 2026.**
