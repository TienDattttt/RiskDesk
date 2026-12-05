#!/usr/bin/env bash
# Daily hot backup of SQL Server 2022 Express DB + RiskDesk Docker volumes (cron-safe).
# Example crontab (02:00 daily):
#   0 2 * * * /bin/bash /opt/riskdesk/deploy/lightsail/backup.sh >> /opt/riskdesk/deploy/lightsail/backups/backup.log 2>&1
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ENV_FILE="${ENV_FILE:-${REPO_ROOT}/.env.lightsail}"
PROJECT_NAME="${COMPOSE_PROJECT_NAME:-riskdesk-prod}"
BACKUP_ROOT="${BACKUP_ROOT:-${SCRIPT_DIR}/backups}"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "ERROR: ${ENV_FILE} not found." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

DATABASE_NAME="${DATABASE_NAME:-fin_distress}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TARGET_DIR="${BACKUP_ROOT}/${STAMP}"

umask 077
mkdir -p "${TARGET_DIR}"

COMPOSE=(docker compose --env-file "${ENV_FILE}" -f "${REPO_ROOT}/compose.yaml" -f "${REPO_ROOT}/compose.lightsail.yaml" -p "${PROJECT_NAME}")
CONTAINER_BAK="/var/opt/mssql/backup/${DATABASE_NAME}_${STAMP}.bak"

echo "[${STAMP}] Backing up SQL Server Express database '${DATABASE_NAME}'..."
"${COMPOSE[@]}" exec -T mssql sh -ec "mkdir -p /var/opt/mssql/backup"
# Note: SQL Server Express does not support WITH COMPRESSION; host gzip compresses the .bak file.
"${COMPOSE[@]}" exec -T mssql sh -ec \
  "SQLCMDPASSWORD=\"\${MSSQL_SA_PASSWORD}\" /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -C -b -Q \"BACKUP DATABASE [${DATABASE_NAME}] TO DISK = N'${CONTAINER_BAK}' WITH CHECKSUM, INIT, STATS = 25;\""

MSSQL_CID="$("${COMPOSE[@]}" ps -q mssql)"
docker cp "${MSSQL_CID}:${CONTAINER_BAK}" "${TARGET_DIR}/${DATABASE_NAME}.bak"
"${COMPOSE[@]}" exec -T mssql rm -f "${CONTAINER_BAK}"

if [[ ! -s "${TARGET_DIR}/${DATABASE_NAME}.bak" ]]; then
  echo "ERROR: Exported SQL backup is empty!" >&2
  exit 1
fi

gzip -9 "${TARGET_DIR}/${DATABASE_NAME}.bak"
chmod 600 "${TARGET_DIR}/${DATABASE_NAME}.bak.gz"

echo "[${STAMP}] Archiving Docker volumes (model-artifacts, reports-data)..."
for vol_suffix in model-artifacts reports-data; do
  vol_name="${PROJECT_NAME}_${vol_suffix}"
  if docker volume inspect "${vol_name}" >/dev/null 2>&1; then
    # Stream archive via stdout so the host user owns the file (never root-owned) under umask 077.
    docker run --rm \
      -v "${vol_name}:/source:ro" \
      alpine:3.21 \
      tar -cz -C /source . > "${TARGET_DIR}/${vol_suffix}.tar.gz"
    chmod 600 "${TARGET_DIR}/${vol_suffix}.tar.gz"
  fi
done

(
  cd "${TARGET_DIR}"
  sha256sum ./*.gz > SHA256SUMS
  chmod 600 SHA256SUMS
)

if [[ -n "${BACKUP_S3_URI:-}" ]] && command -v aws >/dev/null 2>&1; then
  echo "[${STAMP}] Syncing backup to ${BACKUP_S3_URI%/}/${STAMP}/ ..."
  aws s3 sync "${TARGET_DIR}" "${BACKUP_S3_URI%/}/${STAMP}/" --only-show-errors
fi

echo "[${STAMP}] Pruning local backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_ROOT}" -mindepth 1 -maxdepth 1 -type d -mtime +"${RETENTION_DAYS}" -exec rm -rf {} +

echo "[${STAMP}] Backup completed successfully in ${TARGET_DIR}."
