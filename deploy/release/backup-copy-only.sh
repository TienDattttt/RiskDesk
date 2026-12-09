#!/usr/bin/env bash
# Run only after separate approval: creates ONE copy-only backup, changes no app rows.
set -euo pipefail
[[ "${APPROVE_COPY_ONLY_BACKUP:-}" == riskdesk-production ]] || exit 2
stamp=$(date -u +%Y%m%dT%H%M%SZ)
path="/var/opt/mssql/backup/riskdesk-readiness-${stamp}.bak"
# Exact database name is obtained read-only from the running Production API.
database=$(docker exec riskdesk-prod-api-1 python -c 'from sqlalchemy import text;from app.core.config import get_settings;from app.db.session import create_database_engine;e=create_database_engine(get_settings().database_url);c=e.connect();print(c.scalar(text("SELECT DB_NAME()")));c.close();e.dispose()')
[[ "$database" =~ ^[a-zA-Z0-9_]+$ ]] || exit 2
docker exec riskdesk-prod-mssql-1 mkdir -p /var/opt/mssql/backup
docker exec riskdesk-prod-mssql-1 sh -ec 'SQLCMDPASSWORD="$MSSQL_SA_PASSWORD" /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -C -b -Q "$1"' sh "BACKUP DATABASE [$database] TO DISK=N'$path' WITH COPY_ONLY,CHECKSUM,INIT; RESTORE VERIFYONLY FROM DISK=N'$path' WITH CHECKSUM;" >&2
# stdout is binary ONLY, streamed over SSH directly to a restricted local file.
docker exec riskdesk-prod-mssql-1 cat "$path"
echo "Created backup retained for recovery: $path" >&2
