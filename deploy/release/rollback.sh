#!/usr/bin/env bash
set -euo pipefail
[[ "${APPROVED_ROLLBACK:-}" == riskdesk-production ]] || exit 2
: "${ROLLBACK_ROOT:?Immutable old source checkout required}" "${ROLLBACK_ENV_FILE:?}" "${ROLLBACK_BACKEND_IMAGE:?Old local image digest required}"
[[ "$ROLLBACK_BACKEND_IMAGE" == sha256:* ]] || exit 2
docker image inspect "$ROLLBACK_BACKEND_IMAGE" >/dev/null
# Only the temporary image override is removed. Database and data volumes are untouched.
temporary=$(mktemp)
trap 'rm -f "$temporary"' EXIT
printf 'services:\n  api:\n    image: %s\n  worker:\n    image: %s\n  beat:\n    image: %s\n' "$ROLLBACK_BACKEND_IMAGE" "$ROLLBACK_BACKEND_IMAGE" "$ROLLBACK_BACKEND_IMAGE" > "$temporary"
compose=(docker compose --project-directory "$ROLLBACK_ROOT" --env-file "$ROLLBACK_ENV_FILE" -p riskdesk-prod -f "$ROLLBACK_ROOT/compose.yaml" -f "$ROLLBACK_ROOT/compose.lightsail.yaml" -f "$temporary")
"${compose[@]}" config --quiet
"${compose[@]}" stop beat
"${compose[@]}" stop -t 90 worker
"${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 240 api worker
"${compose[@]}" exec -T api python -c "from urllib.request import urlopen;urlopen('http://127.0.0.1:8000/ready',timeout=15).close()"
echo 'Rollback backend ready. Verify paired legacy frontend with retirement worker and new-data preservation before resuming beat.'
