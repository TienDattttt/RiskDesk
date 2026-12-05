#!/usr/bin/env bash
# Preflight-validated production deploy script for RiskDesk on AWS Lightsail Singapore.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ENV_FILE="${ENV_FILE:-${REPO_ROOT}/.env.lightsail}"
PROJECT_NAME="${COMPOSE_PROJECT_NAME:-riskdesk-prod}"
CHECK_ONLY="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check-only) CHECK_ONLY="true"; shift ;;
    --env-file) ENV_FILE="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: bash deploy/lightsail/deploy.sh [--env-file .env.lightsail] [--check-only]"
      exit 0
      ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "ERROR: Environment file not found: ${ENV_FILE}" >&2
  echo "Run: bash deploy/lightsail/generate-env.sh --api-domain ... --web-domain ... --acme-email ..." >&2
  exit 1
fi

PERM="$(stat -c '%a' "${ENV_FILE}" 2>/dev/null || stat -f '%Lp' "${ENV_FILE}" 2>/dev/null || echo '')"
if [[ -n "${PERM}" && "${PERM}" != "600" && "${PERM}" != "400" ]]; then
  echo "ERROR: ${ENV_FILE} has permissions ${PERM}; restrict it with: chmod 600 ${ENV_FILE}" >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

fail() {
  echo "PREFLIGHT ERROR: $1" >&2
  exit 1
}

[[ "${APP_ENV:-}" == "production" ]] || fail "APP_ENV must be 'production' (got '${APP_ENV:-}')."
[[ "${ENABLE_API_DOCS:-false}" == "false" ]] || fail "ENABLE_API_DOCS must be 'false' in production."

REQUIRED_VARS=(
  API_DOMAIN
  ACME_EMAIL
  APP_PUBLIC_URL
  CORS_ORIGINS
  TRUSTED_PROXIES
  MSSQL_SA_PASSWORD
  DB_MIGRATION_PASSWORD
  DB_APP_PASSWORD
  REDIS_PASSWORD
  DATABASE_URL
  MIGRATION_DATABASE_URL
  REDIS_URL
  JWT_SECRET
)

for var in "${REQUIRED_VARS[@]}"; do
  val="${!var:-}"
  [[ -n "${val}" ]] || fail "${var} must not be empty."
  if [[ "${val}" == *"CHANGE_ME"* || "${val}" == *"yourdomain.com"* || "${val}" == *"example.com"* ]]; then
    fail "${var} still contains a placeholder value."
  fi
done

[[ "${#JWT_SECRET}" -ge 32 ]] || fail "JWT_SECRET must be at least 32 characters."
[[ "${DB_MIGRATION_PASSWORD}" != "${DB_APP_PASSWORD}" ]] || fail "DB_MIGRATION_PASSWORD and DB_APP_PASSWORD must differ."
[[ "${MSSQL_SA_PASSWORD}" != "${DB_APP_PASSWORD}" ]] || fail "MSSQL_SA_PASSWORD and DB_APP_PASSWORD must differ."
[[ "${CORS_ORIGINS}" != *"*"* ]] || fail "CORS_ORIGINS must not contain wildcard '*'."
[[ "${APP_PUBLIC_URL}" == https://* ]] || fail "APP_PUBLIC_URL must use https://."

echo "Preflight validation passed for ${ENV_FILE} (API_DOMAIN=${API_DOMAIN})."
if [[ "${CHECK_ONLY}" == "true" ]]; then
  exit 0
fi

cd "${REPO_ROOT}"
echo "Building and starting RiskDesk production stack (${PROJECT_NAME})..."
docker compose \
  --env-file "${ENV_FILE}" \
  -f compose.yaml \
  -f compose.lightsail.yaml \
  -p "${PROJECT_NAME}" \
  up -d --build --wait --wait-timeout 420

echo "Checking internal API readiness..."
docker compose \
  --env-file "${ENV_FILE}" \
  -f compose.yaml \
  -f compose.lightsail.yaml \
  -p "${PROJECT_NAME}" \
  exec -T api python -c "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:8000/ready', timeout=10).read().decode())"

echo "Checking external HTTPS readiness at https://${API_DOMAIN}/ready ..."
if curl --fail --silent --show-error --max-time 15 "https://${API_DOMAIN}/ready"; then
  echo ""
  echo "External HTTPS readiness check PASSED."
else
  echo "WARNING: External https://${API_DOMAIN}/ready did not respond yet (DNS propagation or ACME issuance may still be in progress)." >&2
fi

echo "Pruning unused dangling Docker images..."
docker image prune -f >/dev/null

echo "Deployment complete. Run 'docker compose --env-file ${ENV_FILE} -f compose.yaml -f compose.lightsail.yaml -p ${PROJECT_NAME} ps' to inspect containers."
