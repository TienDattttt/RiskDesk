#!/usr/bin/env bash
# Disaster recovery script: restores SQL Server Express .bak.gz and optional volumes.
# Usage:
#   bash deploy/lightsail/restore.sh --backup-dir deploy/lightsail/backups/<timestamp> --confirm
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ENV_FILE="${ENV_FILE:-${REPO_ROOT}/.env.lightsail}"
PROJECT_NAME="${COMPOSE_PROJECT_NAME:-riskdesk-prod}"
BACKUP_DIR=""
CONFIRM="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --backup-dir) BACKUP_DIR="$2"; shift 2 ;;
    --env-file) ENV_FILE="$2"; shift 2 ;;
    --confirm) CONFIRM="true"; shift ;;
    -h|--help)
      echo "Usage: bash deploy/lightsail/restore.sh --backup-dir <dir> --confirm [--env-file .env.lightsail]"
      exit 0
      ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "${BACKUP_DIR}" || ! -d "${BACKUP_DIR}" ]]; then
  echo "ERROR: Valid --backup-dir is required." >&2
  exit 1
fi
if [[ "${CONFIRM}" != "true" ]]; then
  echo "ERROR: This will OVERWRITE the production database. Re-run with --confirm to proceed." >&2
  exit 1
fi
if [[ ! -f "${ENV_FILE}" ]]; then
  echo "ERROR: ${ENV_FILE} not found." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

DATABASE_NAME="${DATABASE_NAME:-fin_distress}"
BAK_GZ="${BACKUP_DIR}/${DATABASE_NAME}.bak.gz"
[[ -f "${BAK_GZ}" ]] || { echo "ERROR: ${BAK_GZ} not found." >&2; exit 1; }

if [[ -f "${BACKUP_DIR}/SHA256SUMS" ]]; then
  echo "Verifying backup SHA-256 checksums..."
  (cd "${BACKUP_DIR}" && sha256sum -c SHA256SUMS)
fi

COMPOSE=(docker compose --env-file "${ENV_FILE}" -f "${REPO_ROOT}/compose.yaml" -f "${REPO_ROOT}/compose.lightsail.yaml" -p "${PROJECT_NAME}")

echo "Ensuring SQL Server is running and stopping application containers before restore..."
"${COMPOSE[@]}" stop beat worker api || true
"${COMPOSE[@]}" up -d --wait mssql

TMP_BAK="$(mktemp /tmp/riskdesk-restore-XXXXXX.bak)"
trap 'rm -f "${TMP_BAK}"' EXIT
gzip -dc "${BAK_GZ}" > "${TMP_BAK}"

MSSQL_CID="$("${COMPOSE[@]}" ps -q mssql)"
CONTAINER_BAK="/var/opt/mssql/backup/restore_${DATABASE_NAME}.bak"
"${COMPOSE[@]}" exec -T mssql sh -ec "mkdir -p /var/opt/mssql/backup"
docker cp "${TMP_BAK}" "${MSSQL_CID}:${CONTAINER_BAK}"

echo "Restoring SQL Server database '${DATABASE_NAME}'..."
"${COMPOSE[@]}" exec -T mssql sh -ec \
  "SQLCMDPASSWORD=\"\${MSSQL_SA_PASSWORD}\" /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -C -b -Q \"IF DB_ID(N'${DATABASE_NAME}') IS NOT NULL ALTER DATABASE [${DATABASE_NAME}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; RESTORE DATABASE [${DATABASE_NAME}] FROM DISK = N'${CONTAINER_BAK}' WITH REPLACE, STATS = 25; ALTER DATABASE [${DATABASE_NAME}] SET MULTI_USER;\""
"${COMPOSE[@]}" exec -T mssql rm -f "${CONTAINER_BAK}"

for vol_suffix in model-artifacts reports-data; do
  archive="${BACKUP_DIR}/${vol_suffix}.tar.gz"
  vol_name="${PROJECT_NAME}_${vol_suffix}"
  if [[ -f "${archive}" ]]; then
    echo "Restoring volume ${vol_name}..."
    docker run --rm \
      -v "${vol_name}:/target" \
      -v "${BACKUP_DIR}:/backup:ro" \
      alpine:3.21 \
      sh -ec "rm -rf /target/* && tar -xzf /backup/${vol_suffix}.tar.gz -C /target"
  fi
done

echo "Re-linking SQL Server logins/users and applying migrations..."
"${COMPOSE[@]}" run --rm --no-deps db-init

echo "Starting production stack..."
"${COMPOSE[@]}" up -d --wait --wait-timeout 420
echo "Restore complete."
