#!/usr/bin/env sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
env_file="$root/.env"

docker compose version --short
if [ "$(docker info --format '{{.OSType}}')" != linux ]; then
    printf '%s\n' 'Start Docker with Linux containers and rerun this script.' >&2
    exit 1
fi

if [ ! -f "$env_file" ]; then
    random_hex() {
        od -An -v -N "$1" -tx1 /dev/urandom | tr -d '[:space:]'
    }
    password="SqlA9-$(random_hex 24)"
    jwt_secret=$(random_hex 48)
    project="riskdesk-$(random_hex 5)"
    (
        umask 077
        set -C
        cat > "$env_file" <<EOF
COMPOSE_PROJECT_NAME=$project
MSSQL_SA_PASSWORD=$password
DATABASE_URL='mssql+pyodbc://sa:$password@mssql:1433/fin_distress?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes'
REDIS_URL=redis://redis:6379/0
JWT_SECRET=$jwt_secret
CORS_ORIGINS='["http://127.0.0.1:5173","http://localhost:5173"]'
EOF
    )
fi

compose() {
    docker compose --project-directory "$root" --env-file "$env_file" \
        -f "$root/compose.yaml" -f "$root/compose.override.yaml" "$@"
}

case "${1:-}" in
    --mlflow) set -- --profile mlflow ;;
    --research)
        mkdir -p "$root/artifacts"
        RESEARCH_UID=$(id -u) RESEARCH_GID=$(id -g) compose --profile research run --build --rm --no-deps research
        exit 0
        ;;
    '') set -- ;;
    *) printf '%s\n' 'Usage: ./run.sh [--mlflow | --research]' >&2; exit 2 ;;
esac

compose "$@" up --build --wait --wait-timeout 420
binding=$(compose "$@" port web 8080)
printf 'RiskDesk: http://%s/\n' "$binding"
