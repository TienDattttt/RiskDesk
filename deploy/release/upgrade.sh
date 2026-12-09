#!/usr/bin/env bash
# Existing DB/schema only. No provision, import, migration, prune, or volume deletion.
set -euo pipefail
mode=${1:---check-only}
[[ "$mode" == --check-only || "$mode" == --apply ]] || exit 2
: "${RELEASE_SHA:?}" "${RELEASE_BACKEND_IMAGE:?}" "${RELEASE_ENV_FILE:?}" "${RELEASE_COMPOSE_ENV_FILE:?}" "${RELEASE_API_READY_URL:?}"
[[ "$RELEASE_SHA" =~ ^[0-9a-f]{40}$ ]] || { echo 'Invalid release SHA' >&2; exit 2; }
[[ "$RELEASE_BACKEND_IMAGE" == "riskdesk-backend:$RELEASE_SHA" ]] || exit 2
[[ "$RELEASE_API_READY_URL" == https://api-52-77-1-54.sslip.io/ready ]] || { echo 'Official API readiness URL required' >&2; exit 2; }
[[ "${COMPOSE_PROJECT_NAME:-riskdesk-prod}" == riskdesk-prod ]] || exit 2
[[ -f "$RELEASE_ENV_FILE" && -f "$RELEASE_COMPOSE_ENV_FILE" ]] || exit 2
root=$(cd "$(dirname "$0")/../.." && pwd)
compose=(docker compose --project-directory "$root" --env-file "$RELEASE_ENV_FILE" --env-file "$RELEASE_COMPOSE_ENV_FILE" -p riskdesk-prod -f "$root/compose.yaml" -f "$root/compose.lightsail.yaml" -f "$root/deploy/release/compose.upgrade.yaml")
# --quiet validates without printing expanded secrets.
"${compose[@]}" config --quiet
revision=$(docker exec riskdesk-prod-api-1 python -c 'from sqlalchemy import text;from app.core.config import get_settings;from app.db.session import create_database_engine;e=create_database_engine(get_settings().database_url);c=e.connect();print(c.scalar(text("SELECT version_num FROM alembic_version")));c.close();e.dispose()')
[[ "$revision" == 0009 ]] || { echo 'Schema mismatch; requires separately approved migration' >&2; exit 3; }
docker image inspect "$RELEASE_BACKEND_IMAGE" >/dev/null
if [[ "$mode" == --check-only ]]; then echo 'Upgrade preflight passed; no services changed'; exit 0; fi
[[ "${APPROVED_RELEASE_SHA:-}" == "$RELEASE_SHA" ]] || { echo 'Exact release approval required' >&2; exit 4; }
[[ "${BACKUP_RESTORE_VERIFIED:-}" == true ]] || { echo 'Verified backup and restore evidence required' >&2; exit 4; }
# Operator has already frozen writes/drained tasks and recorded old image IDs.
[[ "${WRITES_FROZEN_AND_QUEUE_DRAINED:-}" == true ]] || exit 4
"${compose[@]}" stop beat
"${compose[@]}" stop -t 90 worker
"${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 240 api worker
"${compose[@]}" exec -T api python -c "from urllib.request import urlopen;urlopen('http://127.0.0.1:8000/ready',timeout=15).close()"
# Hard failure stops before the frontend is promoted.
curl --fail --silent --show-error --max-time 20 "${RELEASE_API_READY_URL:?}" >/dev/null
echo 'Backend ready; promote the matching frontend, run smoke, then resume beat explicitly'
