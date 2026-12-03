#!/usr/bin/env bash
# Production / Linux cron runner for Recruitment & Staffing CRM /jobs/* endpoints.
# Example crontab entry (every minute):
#   * * * * * /opt/crm/infra/scripts/run-scheduled-jobs.sh >> /var/log/crm-jobs.log 2>&1

set -euo pipefail

CRM_API_BASE_URL="${CRM_API_BASE_URL:-http://127.0.0.1:8000}"
CRM_JOB_SECRET="${CRM_JOB_SECRET:?CRM_JOB_SECRET must be set}"
WINDOW_KEY="$(date -u +%Y%m%d%H%M)"

for JOB in screening reminders no-show offer-expiry recording-cleanup; do
  curl --fail --silent --show-error -X POST \
    "${CRM_API_BASE_URL%/}/jobs/${JOB}" \
    -H "Content-Type: application/json" \
    -H "X-CRM-Job-Secret: ${CRM_JOB_SECRET}" \
    -H "X-Idempotency-Key: azure-cron-${JOB}-${WINDOW_KEY}" \
    -d '{"triggered_by":"linux_cron"}' >/dev/null
done
