#!/usr/bin/env bash
set -euo pipefail

DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-3306}"
DB_USER="${DB_USER:-crm_backup}"
DB_NAME="${DB_NAME:-crm_db}"
SCRATCH_DB="${SCRATCH_DB:-crm_backup_drill_tmp}"
TMP_DIR="$(mktemp -d)"
DUMP_FILE="${TMP_DIR}/${DB_NAME}_$(date +%Y%m%d_%H%M%S).sql"

cleanup() {
  mysql --host="${DB_HOST}" --port="${DB_PORT}" --user="${DB_USER}" -e "DROP DATABASE IF EXISTS \`${SCRATCH_DB}\`;" || true
  rm -rf "${TMP_DIR}"
}
trap cleanup EXIT

echo "[1/4] Creating consistent logical backup..."
mysqldump --host="${DB_HOST}" --port="${DB_PORT}" --user="${DB_USER}" \
  --single-transaction --routines --triggers --set-gtid-purged=OFF \
  "${DB_NAME}" > "${DUMP_FILE}"
sha256sum "${DUMP_FILE}"

echo "[2/4] Restoring into scratch verification database ${SCRATCH_DB}..."
mysql --host="${DB_HOST}" --port="${DB_PORT}" --user="${DB_USER}" \
  -e "DROP DATABASE IF EXISTS \`${SCRATCH_DB}\`; CREATE DATABASE \`${SCRATCH_DB}\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
mysql --host="${DB_HOST}" --port="${DB_PORT}" --user="${DB_USER}" "${SCRATCH_DB}" < "${DUMP_FILE}"

echo "[3/4] Comparing base table counts & company rows..."
SRC_TABLES=$(mysql -N -B --host="${DB_HOST}" --port="${DB_PORT}" --user="${DB_USER}" -e "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='${DB_NAME}' AND TABLE_TYPE='BASE TABLE';")
DST_TABLES=$(mysql -N -B --host="${DB_HOST}" --port="${DB_PORT}" --user="${DB_USER}" -e "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='${SCRATCH_DB}' AND TABLE_TYPE='BASE TABLE';")
SRC_COMPANIES=$(mysql -N -B --host="${DB_HOST}" --port="${DB_PORT}" --user="${DB_USER}" -e "SELECT COUNT(*) FROM companies;" "${DB_NAME}")
DST_COMPANIES=$(mysql -N -B --host="${DB_HOST}" --port="${DB_PORT}" --user="${DB_USER}" -e "SELECT COUNT(*) FROM companies;" "${SCRATCH_DB}")

if [ "${SRC_TABLES}" != "${DST_TABLES}" ] || [ "${SRC_COMPANIES}" != "${DST_COMPANIES}" ]; then
  echo "ERROR: Parity mismatch src_tables=${SRC_TABLES} dst_tables=${DST_TABLES} src_companies=${SRC_COMPANIES} dst_companies=${DST_COMPANIES}"
  exit 1
fi

echo "[4/4] MySQL 8 backup & restore drill PASSED (${DST_TABLES} tables, ${DST_COMPANIES} companies)."
