#!/usr/bin/env bash
set -euo pipefail

# PostgreSQL 16 Backup & Restore Drill (Azure Database for PostgreSQL B1MS or Local Linux PostgreSQL)
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-5432}"
DB_USER="${DB_USER:-crm_backup}"
DB_NAME="${DB_NAME:-crm_db}"
PGSSLMODE="${PGSSLMODE:-require}"
export PGSSLMODE
SCRATCH_DB="${SCRATCH_DB:-crm_backup_drill_tmp}"
TMP_DIR="$(mktemp -d)"
DUMP_FILE="${TMP_DIR}/${DB_NAME}_$(date +%Y%m%d_%H%M%S).dump"

cleanup() {
  psql --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" --dbname=postgres \
    -v ON_ERROR_STOP=0 -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${SCRATCH_DB}' AND pid <> pg_backend_pid();" >/dev/null 2>&1 || true
  psql --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" --dbname=postgres \
    -v ON_ERROR_STOP=0 -c "DROP DATABASE IF EXISTS ${SCRATCH_DB};" >/dev/null 2>&1 || true
  rm -rf "${TMP_DIR}"
}
trap cleanup EXIT

echo "[1/4] Creating consistent PostgreSQL logical backup from ${DB_HOST}:${DB_PORT}/${DB_NAME}..."
pg_dump --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" \
  --format=custom --no-owner --no-acl "${DB_NAME}" > "${DUMP_FILE}"
sha256sum "${DUMP_FILE}"

echo "[2/4] Restoring into isolated scratch verification database ${SCRATCH_DB}..."
psql --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" --dbname=postgres \
  -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS ${SCRATCH_DB}; CREATE DATABASE ${SCRATCH_DB};"
pg_restore --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" \
  --dbname="${SCRATCH_DB}" --no-owner --no-acl --single-transaction "${DUMP_FILE}"

echo "[3/4] Comparing base table counts, v_report_* views & company rows..."
SRC_TABLES=$(psql --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" --dbname="${DB_NAME}" -t -A -c "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';")
DST_TABLES=$(psql --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" --dbname="${SCRATCH_DB}" -t -A -c "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';")
SRC_VIEWS=$(psql --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" --dbname="${DB_NAME}" -t -A -c "SELECT COUNT(*) FROM information_schema.views WHERE table_schema='public';")
DST_VIEWS=$(psql --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" --dbname="${SCRATCH_DB}" -t -A -c "SELECT COUNT(*) FROM information_schema.views WHERE table_schema='public';")
SRC_COMPANIES=$(psql --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" --dbname="${DB_NAME}" -t -A -c "SELECT COUNT(*) FROM companies;")
DST_COMPANIES=$(psql --host="${DB_HOST}" --port="${DB_PORT}" --username="${DB_USER}" --dbname="${SCRATCH_DB}" -t -A -c "SELECT COUNT(*) FROM companies;")

if [ "${SRC_TABLES}" != "${DST_TABLES}" ] || [ "${SRC_VIEWS}" != "${DST_VIEWS}" ] || [ "${SRC_COMPANIES}" != "${DST_COMPANIES}" ]; then
  echo "ERROR: Parity mismatch src_tables=${SRC_TABLES} dst_tables=${DST_TABLES} src_views=${SRC_VIEWS} dst_views=${DST_VIEWS} src_companies=${SRC_COMPANIES} dst_companies=${DST_COMPANIES}"
  exit 1
fi

echo "[4/4] PostgreSQL backup & restore drill PASSED (${DST_TABLES} tables, ${DST_VIEWS} views, ${DST_COMPANIES} companies)."
