# RiskDesk Production Cleanup & Deployment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Clean up confirmed development junk (Group A) and package, harden, and document RiskDesk for production deployment on Vercel (`sin1`) and a single AWS Lightsail Singapore instance (all-in-one Docker Compose with Caddy auto-HTTPS, SQL Server 2022 Express, and authenticated Redis).

**Architecture:** Frontend deploys from `frontend/` to Vercel as a static Vite SPA (`VITE_API_URL=https://api.<domain>`) with strict security headers and immutable asset caching. Backend deploys to AWS Lightsail Singapore (`4 GB RAM / 2 vCPU`) using `compose.yaml` + `compose.lightsail.yaml` over a pinned Docker subnet (`172.28.0.0/24`), with Caddy terminating HTTPS and forwarding real client IPs, least-privilege SQL Server Express principals (`riskdesk_migrator` vs `riskdesk_app`), and non-evicting authenticated Redis.

**Tech Stack:** FastAPI, Uvicorn, SQLAlchemy/pyodbc (SQL Server 2022 Express), Celery + Redis 7.4, Caddy 2.9, Vite 8 + React 19, Vercel, Docker Compose, Ubuntu 24.04 Bash scripts.

**Spec:** [docs/superpowers/specs/2026-12-06-production-deploy-design.md](file:///f:/RiskDesk/docs/superpowers/specs/2026-12-06-production-deploy-design.md)

## Global Constraints

- Database engine must remain SQL Server (`mssql+pyodbc`, ODBC Driver 18, `sp_getapplock`); production self-hosted edition must be `MSSQL_PID=Express` (never `Developer`).
- Keep `artifacts/chapter3-riskdesk/`, `artifacts/word-riskdesk/`, `artifacts/rewrite-32-33/`, `artifacts/rewrite-35/`, local `.env`, and all tracked research/CI directories (`research/`, `release/validation/`, `ml_release/`, `*.ipynb`, `compose.override.yaml`, `compose.dev.yaml`, `run.*`) intact.
- Preserve existing uncommitted `APP_PUBLIC_URL` and `SMTP_*` additions in `compose.yaml` and `.env.production.example`.
- Do not break `frontend/nginx.conf` security header tests (`test_nginx_security_headers_survive_location_header_inheritance`) or local Compose development (`compose.yaml` + `compose.override.yaml`).
- `MSSQL_SA_PASSWORD` must never be injected into runtime services (`api`, `worker`, `beat`, `release-init`).
- Redis must enforce authentication (`--requirepass`) and `--maxmemory-policy noeviction` so JWT revocations and Celery tasks are never evicted.
- Frontend tests and builds target Node `24.14.0`; backend tests target Python `3.11` (via Docker `backend/Dockerfile` `test` target when host Python/Node differs).

## Review Focus

1. **SQL password/identifier safety in `provision_lightsail.py`:** Passwords containing single quotes (`'`) or invalid database identifiers containing `]` must be escaped/rejected so SQL provisioning never fails or permits SQL injection (pinned in Task 3).
2. **Cross-origin headers & preflight caching under `APP_ENV=production`:** `CORSMiddleware` must expose `X-Request-ID`, `Content-Disposition`, and `Retry-After`, return `Access-Control-Max-Age: 600` on `OPTIONS` preflight for allowed origins, and omit `Access-Control-Allow-Origin` for disallowed origins (pinned in Task 2).
3. **Production env secret & permission validation in `deploy.sh`:** Deploying with unedited placeholder values (`yourdomain.com`, `CHANGE_ME`) or missing required secrets must fail fast before starting containers (pinned in Task 6).
4. **Compose overlay isolation (`compose.yaml` + `compose.lightsail.yaml`):** Rendered Compose config must hide `web` behind a profile, expose zero host ports on `mssql`/`redis`, pin subnet `172.28.0.0/24`, cap container memory + log rotation, and omit `MSSQL_SA_PASSWORD` from runtime services (pinned in Task 5).
5. **Vercel security headers & Vite 8 build output:** `frontend/vercel.json` must enforce HSTS, strict CSP (no `unsafe-eval`), frame/MIME/referrer/permissions headers, immutable `/assets/*` cache, and `no-cache` HTML; `npm run build` on Node 24 must emit clean production chunks with `sourcemap: false` (pinned in Task 4).

## File Structure

- Modify: `.gitignore` — ignore local backup outputs (`deploy/lightsail/backups/`).
- Modify: `backend/app/main.py` — expose `Content-Disposition`, `Retry-After` and add `max_age=600` in `CORSMiddleware`.
- Modify: `compose.yaml` — pass `ENABLE_API_DOCS` in `x-runtime-env` (preserving `APP_PUBLIC_URL` & `SMTP_*`).
- Create: `backend/app/db/provision_lightsail.py` — idempotent SQL Server Express DB + least-privilege `riskdesk_migrator` & `riskdesk_app` login/user bootstrap.
- Create: `backend/tests/test_production_deploy.py` — tests covering CORS cross-origin headers, `compose.yaml`, `frontend/vercel.json`, `deploy/lightsail/Caddyfile`, and `compose.lightsail.yaml`.
- Create: `backend/tests/test_provision_lightsail.py` — unit tests for SQL generation, escaping, and validation in `provision_lightsail.py`.
- Create: `frontend/vercel.json` — Vercel static SPA build, security headers, and cache-control rules.
- Modify: `frontend/vite.config.ts` — disable production sourcemaps and configure vendor chunk splitting.
- Modify: `frontend/.env.example` — document `VITE_API_URL` for Vercel production.
- Create: `compose.lightsail.yaml` — Lightsail production Compose overlay (Caddy, SQL Server Express, authenticated Redis, pinned subnet, resource limits, log rotation, `web` profile exclusion).
- Create: `deploy/lightsail/Caddyfile` — auto-HTTPS reverse proxy for `/api/*`, `/health`, `/ready` with compression, 10 MB body limit, and security headers.
- Create: `.env.lightsail.example` — documented Lightsail production environment template.
- Create: `deploy/lightsail/setup-host.sh` — Ubuntu 24.04 host hardening (Docker, 2 GB swap, UFW, fail2ban, unattended-upgrades, Docker log rotation).
- Create: `deploy/lightsail/generate-env.sh` — cryptographically random `.env.lightsail` generator (`chmod 600`, URL-safe secrets).
- Create: `deploy/lightsail/deploy.sh` — preflight-validated production build, migrate, release-init, start, and readiness verification script.
- Create: `deploy/lightsail/backup.sh` — daily SQL Server hot `.bak` + Docker volume backup with 14-day retention and optional off-host sync hook.
- Create: `deploy/lightsail/restore.sh` — documented disaster-recovery restore script for SQL Server `.bak` and volumes.
- Create: `docs/deploy-production.md` — step-by-step Vercel + AWS Lightsail Singapore Go-Live & operations runbook.

---

### Task 1: Workspace Junk Cleanup (Group A) & Ignore Guardrails

**Files:**
- Delete (untracked/ignored): `artifacts/bankruptcy-*.log`, `artifacts/openapi.json`, `artifacts/admin-role-only/`, `backend/app/modules/bankruptcy/__pycache__/`, `research/bankruptcy/__pycache__/`, `research/bankruptcy/tests/__pycache__/`, `frontend/dist/`
- Modify: `.gitignore`

**Interfaces:**
- Consumes: none
- Produces: clean working tree with Group B thesis directories preserved and `deploy/lightsail/backups/` ignored.

- [ ] **Step 1: Verify Group A files exist and Group B directories are identified before deletion**

Run:
```powershell
Get-ChildItem -Path artifacts -Force | Select-Object Name
```
Expected: Lists both Group A items (`bankruptcy-*.log`, `openapi.json`, `admin-role-only`) and Group B directories (`chapter3-riskdesk`, `word-riskdesk`, `rewrite-32-33`, `rewrite-35`).

- [ ] **Step 2: Remove only Group A junk files and build/bytecode caches**

Run:
```powershell
Remove-Item -Force -ErrorAction SilentlyContinue `
  artifacts/bankruptcy-e2e-final.log, `
  artifacts/bankruptcy-e2e-retry.log, `
  artifacts/bankruptcy-e2e.log, `
  artifacts/bankruptcy-final-build.log, `
  artifacts/bankruptcy-frontend.log, `
  artifacts/bankruptcy-regression.log, `
  artifacts/bankruptcy-web-build.log, `
  artifacts/openapi.json
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue `
  artifacts/admin-role-only, `
  backend/app/modules/bankruptcy/__pycache__, `
  research/bankruptcy/__pycache__, `
  research/bankruptcy/tests/__pycache__, `
  frontend/dist
```

- [ ] **Step 3: Add `deploy/lightsail/backups/` and `*.bak` verification to `.gitignore`**

Edit `.gitignore` to ensure `deploy/lightsail/backups/` is ignored alongside existing `*.bak` and `.env.*` rules.

- [ ] **Step 4: Verify Group A is gone and Group B + `.env` remain untouched**

Run:
```powershell
Get-ChildItem -Path artifacts -Force | Select-Object Name
Test-Path .env
git status --ignored -s
```
Expected:
- `artifacts/` contains ONLY `chapter3-riskdesk`, `rewrite-32-33`, `rewrite-35`, `word-riskdesk`.
- `Test-Path .env` returns `True`.
- No `__pycache__/` or `frontend/dist/` appear in `git status --ignored -s`.

- [ ] **Step 5: Commit `.gitignore` update**

```bash
git add .gitignore
git commit -m "chore: ignore lightsail backup directory and clean dev artifacts"
```

---

### Task 2: Backend Cross-Origin Hardening & Compose Runtime Env Wiring

**Files:**
- Modify: `backend/app/main.py:86-94`
- Modify: `compose.yaml:8-31`
- Test: `backend/tests/test_production_deploy.py`

**Interfaces:**
- Consumes: `app.main.create_app`, `app.core.config.Settings`
- Produces: cross-origin safe `CORSMiddleware` (`expose_headers=[REQUEST_ID_HEADER, "Content-Disposition", "Retry-After"]`, `max_age=600`) and `ENABLE_API_DOCS` env wiring in `compose.yaml`.

- [ ] **Step 1: Write failing tests in `backend/tests/test_production_deploy.py`**

Create `backend/tests/test_production_deploy.py` with:
```python
from pathlib import Path
from fastapi.testclient import TestClient
from app.core.config import Settings
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _prod_settings(**overrides):
    return Settings(
        _env_file=None,
        env="production",
        database_url="mssql+pyodbc://db:1433/fin_distress?driver=ODBC+Driver+18+for+SQL+Server",
        redis_url="redis://:secret@redis:6379/0",
        jwt_secret="x" * 40,
        cors_origins=["https://riskdesk.example.com"],
        **overrides,
    )


def test_cors_exposes_download_and_rate_limit_headers_and_caches_preflight():
    client = TestClient(create_app(_prod_settings()))
    try:
        preflight = client.options(
            "/api/v1/reports/1/download",
            headers={
                "Origin": "https://riskdesk.example.com",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Authorization",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == "https://riskdesk.example.com"
        assert preflight.headers.get("access-control-max-age") == "600"

        actual = client.get("/health", headers={"Origin": "https://riskdesk.example.com"})
        exposed = {h.strip().lower() for h in actual.headers.get("access-control-expose-headers", "").split(",")}
        assert {"x-request-id", "content-disposition", "retry-after"}.issubset(exposed)

        disallowed = client.get("/health", headers={"Origin": "https://evil.example.com"})
        assert "access-control-allow-origin" not in disallowed.headers
    finally:
        client.close()


def test_compose_wires_enable_api_docs_and_smtp_env():
    compose = (REPO_ROOT / "compose.yaml").read_text(encoding="utf-8")
    for key in ("ENABLE_API_DOCS:", "APP_PUBLIC_URL:", "SMTP_HOST:", "TRUSTED_PROXIES:", "CORS_ORIGINS:"):
        assert key in compose
```

- [ ] **Step 2: Run test to verify it fails**

Run via Docker backend test container (or local pytest if backend deps installed):
```powershell
docker build --target test -f backend/Dockerfile -t riskdesk-backend-test .
docker run --rm -v "${PWD}:/workspace" -w /workspace/backend riskdesk-backend-test pytest tests/test_production_deploy.py -v
```
Expected: FAIL (`access-control-max-age` is None, `content-disposition` / `retry-after` missing from `expose-headers`, `ENABLE_API_DOCS:` missing from `compose.yaml`).

- [ ] **Step 3: Update `backend/app/main.py` and `compose.yaml`**

- In `backend/app/main.py`, update `CORSMiddleware`:
  - `expose_headers=[REQUEST_ID_HEADER, "Content-Disposition", "Retry-After"]`
  - `max_age=600`
- In `compose.yaml` under `x-runtime-env`, add:
  - `ENABLE_API_DOCS: ${ENABLE_API_DOCS:-false}`
  (Keep existing uncommitted `APP_PUBLIC_URL` and `SMTP_*` entries intact.)

- [ ] **Step 4: Run test to verify it passes (plus existing security guard unit tests)**

Run:
```powershell
docker build --target test -f backend/Dockerfile -t riskdesk-backend-test .
docker run --rm -v "${PWD}:/workspace" -w /workspace/backend riskdesk-backend-test pytest tests/test_production_deploy.py tests/test_database_config.py tests/test_security_guards.py -k "not security_stack and not security_database" -v
```
Expected: PASS (0 failures, 0 skipped).

- [ ] **Step 5: Commit**

```bash
git add backend/app/main.py compose.yaml .env.production.example backend/tests/test_production_deploy.py
git commit -m "feat(security): expose cross-origin headers, cache CORS preflight, and wire ENABLE_API_DOCS"
```

---

### Task 3: Least-Privilege SQL Server Express Bootstrap (`provision_lightsail.py`)

**Files:**
- Create: `backend/app/db/provision_lightsail.py`
- Test: `backend/tests/test_provision_lightsail.py`

**Interfaces:**
- Consumes: `app.db.bootstrap.ensure_database`, `app.db.session.create_database_engine`, `app.db.session.sql_server_url`
- Produces:
  - `validate_identifier(name: str) -> str`
  - `quote_tsql_literal(value: str) -> str`
  - `build_principal_statements(database_name: str, migrator_login: str, migrator_password: str, app_login: str, app_password: str) -> tuple[list[str], list[str]]` (returns `(master_statements, db_statements)`)
  - `provision_principals(sa_url: str, *, migrator_login: str, migrator_password: str, app_login: str, app_password: str) -> None`
  - CLI entrypoint `python -m app.db.provision_lightsail` reading `MSSQL_SA_URL` (or building from `MSSQL_HOST`/`MSSQL_PORT`/`DATABASE_NAME`/`MSSQL_SA_PASSWORD`), `DB_MIGRATION_USER` (default `riskdesk_migrator`), `DB_MIGRATION_PASSWORD`, `DB_APP_USER` (default `riskdesk_app`), `DB_APP_PASSWORD`.

- [ ] **Step 1: Write failing unit tests in `backend/tests/test_provision_lightsail.py`**

Tests to include:
- `test_validate_identifier_accepts_safe_names_and_rejects_injection`: accepts `fin_distress`, `riskdesk_app`, rejects `""`, `"bad]name"`, `"a; DROP TABLE x"`, `"1starts_digit"`.
- `test_quote_tsql_literal_escapes_single_quotes`: `quote_tsql_literal("p'a'ss")` == `"N'p''a''ss'"`.
- `test_build_principal_statements_grants_least_privilege_roles`:
  - `master_statements` create/alter logins for both `riskdesk_migrator` and `riskdesk_app` with `CHECK_POLICY = ON`, `DEFAULT_DATABASE = [fin_distress]`, never granting `sysadmin` or `serveradmin`.
  - `db_statements` create users in `[fin_distress]`, add `riskdesk_migrator` to `db_owner`, add `riskdesk_app` to `db_datareader` and `db_datawriter` (and NEVER `db_owner` or `db_ddladmin`).
- `test_build_principal_statements_rejects_empty_or_identical_passwords_or_same_login`: raises `ValueError` if either password is blank (< 12 chars), if `migrator_password == app_password`, or if `migrator_login == app_login`.

- [ ] **Step 2: Run test to verify it fails**

Run:
```powershell
docker run --rm -v "${PWD}:/workspace" -w /workspace/backend riskdesk-backend-test pytest tests/test_provision_lightsail.py -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'app.db.provision_lightsail'`.

- [ ] **Step 3: Implement `backend/app/db/provision_lightsail.py`**

Implement `validate_identifier`, `quote_tsql_literal`, `build_principal_statements`, `provision_principals`, and `main()`:
- `validate_identifier` enforces `^[A-Za-z_][A-Za-z0-9_]{0,63}$`.
- `build_principal_statements` generates idempotent T-SQL (`IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = ...) CREATE LOGIN ... ELSE ALTER LOGIN ...` for `master`, and `IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = ...) CREATE USER ...` + `ALTER ROLE ... ADD MEMBER ...` for the target database).
- `provision_principals` calls `ensure_database(sa_url)`, runs `master_statements` on `database="master"` (`AUTOCOMMIT`), then runs `db_statements` on the target database (`AUTOCOMMIT`), disposing engines in `finally` blocks and never logging passwords.
- `main()` reads `MSSQL_SA_PASSWORD`, `DB_MIGRATION_PASSWORD`, `DB_APP_PASSWORD`, `DATABASE_NAME` (default `fin_distress`), `MSSQL_HOST` (default `mssql`), `MSSQL_PORT` (default `1433`), `DB_MIGRATION_USER` (default `riskdesk_migrator`), `DB_APP_USER` (default `riskdesk_app`), constructs the `mssql+pyodbc` URL via `sqlalchemy.URL.create` (safely handling any special characters in `MSSQL_SA_PASSWORD`), and calls `provision_principals`.

- [ ] **Step 4: Run test to verify it passes**

Run:
```powershell
docker build --target test -f backend/Dockerfile -t riskdesk-backend-test .
docker run --rm -v "${PWD}:/workspace" -w /workspace/backend riskdesk-backend-test pytest tests/test_provision_lightsail.py -v
```
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/db/provision_lightsail.py backend/tests/test_provision_lightsail.py
git commit -m "feat(db): add idempotent least-privilege SQL Server principal bootstrap for Lightsail"
```

---

### Task 4: Vercel Frontend Production Packaging (`vercel.json`, Vite 8 Build Optimization, `.env.example`)

**Files:**
- Create: `frontend/vercel.json`
- Modify: `frontend/vite.config.ts`
- Modify: `frontend/.env.example`
- Test: `backend/tests/test_production_deploy.py` (append Vercel config tests)

**Interfaces:**
- Consumes: `frontend/package.json` (`npm test`, `npm run build`), `frontend/src/lib/api.ts` (`VITE_API_URL`)
- Produces: Vercel production configuration (`frontend/vercel.json`) with security + cache headers and optimized Vite 8 production build (`sourcemap: false`, vendor chunk splitting).

- [ ] **Step 1: Add failing Vercel security/caching tests to `backend/tests/test_production_deploy.py`**

Append `test_vercel_config_enforces_security_and_cache_headers`:
- Parses `frontend/vercel.json` as JSON.
- Asserts `framework == "vite"`, `buildCommand == "npm run build"`, `outputDirectory == "dist"`.
- Asserts global header rule (`/(.*)`) includes:
  - `Strict-Transport-Security` containing `max-age=63072000`, `includeSubDomains`, `preload`
  - `X-Content-Type-Options == "nosniff"`
  - `X-Frame-Options == "DENY"`
  - `Referrer-Policy == "strict-origin-when-cross-origin"`
  - `Permissions-Policy` disabling camera, microphone, geolocation
  - `Cross-Origin-Opener-Policy == "same-origin"`
  - `Content-Security-Policy` containing `default-src 'self'`, `script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, `upgrade-insecure-requests`, and NOT containing `unsafe-eval`.
- Asserts `/assets/(.*)` rule sets `Cache-Control` containing `immutable` and `max-age=31536000`.
- Asserts `/` and `/index.html` rule sets `Cache-Control` containing `no-cache`.

- [ ] **Step 2: Run test to verify it fails**

Run:
```powershell
docker run --rm -v "${PWD}:/workspace" -w /workspace/backend riskdesk-backend-test pytest tests/test_production_deploy.py::test_vercel_config_enforces_security_and_cache_headers -v
```
Expected: FAIL with `FileNotFoundError` for `frontend/vercel.json`.

- [ ] **Step 3: Create `frontend/vercel.json`, update `frontend/vite.config.ts` and `frontend/.env.example`**

- Create `frontend/vercel.json` with the exact security headers, cache headers, and Vite build settings from the spec.
- Update `frontend/vite.config.ts`:
  - Add `build: { sourcemap: false, target: 'es2022', rollupOptions: { output: { manualChunks(id) { ... } } } }` (splitting `react`/`react-dom`, `recharts`, `@phosphor-icons`, `@refinitiv-ui` — verify exact Vite 8 compatibility when building and adjust if Vite 8 Rolldown expects `advancedChunks` or accepts function `manualChunks`).
- Update `frontend/.env.example` with clear comments documenting `VITE_API_URL=https://api.yourdomain.com` for Vercel production.

- [ ] **Step 4: Run backend config test + Node 24 frontend tests & production build**

Run:
```powershell
docker run --rm -v "${PWD}:/workspace" -w /workspace/backend riskdesk-backend-test pytest tests/test_production_deploy.py tests/test_security_guards.py -k "vercel or nginx" -v
docker run --rm -v "${PWD}/frontend:/app" -w /app node:24.14.0-bookworm-slim sh -c "npm test && npm run build"
```
Verify:
- Both pytest tests PASS (including untouched `test_nginx_security_headers_survive_location_header_inheritance`).
- `npm test` exits 0 with `# skipped 0`.
- `npm run build` exits 0, outputs separated vendor chunks in `frontend/dist/assets/`, and produces zero `.map` files.
- Remove generated `frontend/dist/` after verification so workspace stays clean.

- [ ] **Step 5: Commit**

```bash
git add frontend/vercel.json frontend/vite.config.ts frontend/.env.example backend/tests/test_production_deploy.py
git commit -m "feat(frontend): add Vercel security headers, caching config, and Vite production chunking"
```

---

### Task 5: Lightsail All-in-One Docker Compose Overlay & Caddy Auto-HTTPS

**Files:**
- Create: `compose.lightsail.yaml`
- Create: `deploy/lightsail/Caddyfile`
- Create: `.env.lightsail.example`
- Test: `backend/tests/test_production_deploy.py` (append Lightsail Compose & Caddyfile tests)

**Interfaces:**
- Consumes: `compose.yaml`, `backend/app/db/provision_lightsail.py`
- Produces: production overlay `compose.lightsail.yaml`, reverse proxy `deploy/lightsail/Caddyfile`, and `.env.lightsail.example`.

- [ ] **Step 1: Add failing Lightsail Compose & Caddyfile tests to `backend/tests/test_production_deploy.py`**

Append two tests:
1. `test_caddyfile_enforces_https_headers_body_limit_and_api_allowlist`:
   - Reads `deploy/lightsail/Caddyfile`.
   - Asserts `{$API_DOMAIN}` site block, `encode zstd gzip`, `max_size 10MB`, `Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `-Server`, reverse proxy to `api:8000` only for `/api/*`, `/health`, `/ready`, and fallback `respond 404`.
2. `test_lightsail_compose_hardening_and_secret_isolation`:
   - Reads `compose.lightsail.yaml` (parsed via PyYAML or text/YAML checks; note `pyyaml` is installed via backend/uvicorn or parse via `yaml.safe_load` — verify availability).
   - Asserts:
     - `services.mssql.environment.MSSQL_PID == "Express"` and `"ports" not in services["mssql"]`.
     - `services.redis` command includes `--requirepass`, `--maxmemory-policy`, `noeviction`, `--appendonly`, and `"ports" not in services["redis"]`.
     - `services.web.profiles` contains `"bundled-web"`.
     - `services.db-init` runs `app.db.provision_lightsail` and `alembic upgrade head`.
     - Neither `api`, `worker`, `beat`, nor `release-init` references `MSSQL_SA_PASSWORD`.
     - Fixed subnet `172.28.0.0/24` is defined under `networks.riskdesk-internal`.
     - Every long-running service (`caddy`, `api`, `worker`, `beat`, `mssql`, `redis`) defines `logging` rotation and `mem_limit`.
     - `.env.lightsail.example` exists and sets `APP_ENV=production`, `ENABLE_API_DOCS=false`, `TRUSTED_PROXIES='["172.28.0.0/24"]'`.

- [ ] **Step 2: Run test to verify it fails**

Run:
```powershell
docker run --rm -v "${PWD}:/workspace" -w /workspace/backend riskdesk-backend-test pytest tests/test_production_deploy.py -k "caddyfile or lightsail" -v
```
Expected: FAIL (`FileNotFoundError`).

- [ ] **Step 3: Create `deploy/lightsail/Caddyfile`, `compose.lightsail.yaml`, and `.env.lightsail.example`**

- `deploy/lightsail/Caddyfile`:
  - Global options `{ email {$ACME_EMAIL} }`
  - `{$API_DOMAIN}` block with `encode zstd gzip`, `request_body { max_size 10MB }`, security headers (`Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `-Server`), matcher `@api_routes path /api/* /health /ready` handled by `reverse_proxy api:8000`, and `handle { respond 404 }`.
- `compose.lightsail.yaml`:
  - Pinned network `riskdesk-internal` (`driver: bridge`, `ipam.config[0].subnet: 172.28.0.0/24`).
  - Shared YAML anchors for `x-logging` (`json-file`, `max-size: "10m"`, `max-file: "5"`), `x-app-security` (`security_opt: ["no-new-privileges:true"]`, `cap_drop: ["ALL"]`), and `x-lightsail-runtime-env` using `riskdesk_app` SQL login (`Encrypt=yes&TrustServerCertificate=yes`) and authenticated `redis://:${REDIS_PASSWORD}@redis:6379/0`.
  - Services: `mssql` (2022 pinned digest, `MSSQL_PID: Express`, `MSSQL_MEMORY_LIMIT_MB: ${MSSQL_MEMORY_LIMIT_MB:-1400}`, `mem_limit: 1600m`), `redis` (7.4 pinned digest, `--requirepass`, `--maxmemory 256mb --maxmemory-policy noeviction`, `mem_limit: 320m`), `db-init` (only service besides `mssql` receiving `MSSQL_SA_PASSWORD`, plus `DB_MIGRATION_PASSWORD` & `DB_APP_PASSWORD`, runs `python -m app.db.provision_lightsail && alembic upgrade head`), `release-init`, `api` (Uvicorn `--workers ${UVICORN_WORKERS:-2} --limit-concurrency 100 --timeout-keep-alive 5 --no-access-log --no-proxy-headers`, `mem_limit: 1024m`), `worker` (Celery `--concurrency=${CELERY_CONCURRENCY:-2} --max-tasks-per-child=200 --max-memory-per-child=350000`, `mem_limit: 900m`), `beat` (`mem_limit: 256m`), `caddy` (`caddy:2.9-alpine`, ports `80:80`, `443:443`, `443:443/udp`, `cap_drop: ["ALL"]`, `cap_add: ["NET_BIND_SERVICE"]`, `mem_limit: 128m`), `web` (`profiles: ["bundled-web"]`).
  - Volumes: `mssql-data`, `redis-data`, `caddy-data`, `caddy-config`.
- `.env.lightsail.example`: Complete template with clear comments, strong-secret reminders, `TRUSTED_PROXIES='["172.28.0.0/24"]'`, `APP_ENV=production`, `ENABLE_API_DOCS=false`, SMTP/Resend variables.

- [ ] **Step 4: Validate with pytest AND `docker compose config`**

Run:
```powershell
docker run --rm -v "${PWD}:/workspace" -w /workspace/backend riskdesk-backend-test pytest tests/test_production_deploy.py -v
docker compose --env-file .env.lightsail.example -f compose.yaml -f compose.lightsail.yaml config --quiet
```
Also verify local dev compose still validates cleanly:
```powershell
docker compose -f compose.yaml -f compose.override.yaml config --quiet
```
Expected: All pytest tests PASS; both `docker compose config` commands exit 0 with zero errors.

- [ ] **Step 5: Commit**

```bash
git add compose.lightsail.yaml deploy/lightsail/Caddyfile .env.lightsail.example backend/tests/test_production_deploy.py
git commit -m "feat(deploy): add AWS Lightsail all-in-one Compose overlay and Caddy auto-HTTPS config"
```

---

### Task 6: Lightsail Operational Scripts & Production Go-Live Runbook

**Files:**
- Create: `deploy/lightsail/setup-host.sh`
- Create: `deploy/lightsail/generate-env.sh`
- Create: `deploy/lightsail/deploy.sh`
- Create: `deploy/lightsail/backup.sh`
- Create: `deploy/lightsail/restore.sh`
- Create: `docs/deploy-production.md`
- Modify: `README.md` (add short link to `docs/deploy-production.md` under Triển khai production)

**Interfaces:**
- Consumes: `compose.yaml`, `compose.lightsail.yaml`, `.env.lightsail.example`, `deploy/lightsail/Caddyfile`
- Produces: repeatable host setup, secret generator, guarded deploy script, daily backup + restore scripts, and complete Go-Live runbook.

- [ ] **Step 1: Create `deploy/lightsail/setup-host.sh` and `deploy/lightsail/generate-env.sh`**

- `setup-host.sh` (`set -euo pipefail`, must run as root/sudo on Ubuntu 24.04):
  - Installs Docker Engine + `docker-compose-plugin` from official Docker apt repo (idempotent).
  - Creates 2 GB `/swapfile` if no swap exists, sets `chmod 600`, persists in `/etc/fstab`, configures `vm.swappiness=10`.
  - Configures UFW (`default deny incoming`, `default allow outgoing`, allow `OpenSSH`, `80/tcp`, `443/tcp`, `443/udp`, enable non-interactively).
  - Installs & enables `fail2ban` (sshd jail) and `unattended-upgrades`.
  - Writes `/etc/docker/daemon.json` with `json-file` log rotation defaults (`10m` x `5`) and restarts Docker.
- `generate-env.sh` (`set -euo pipefail`):
  - Prompts or accepts `--api-domain`, `--web-domain`, `--acme-email`, `--output` (default `.env.lightsail`).
  - Refuses to overwrite existing `.env.lightsail` unless `--force` is passed.
  - Generates cryptographically random URL-safe alphanumeric secrets (`openssl rand` / `python3`) meeting SQL Server complexity rules (uppercase + lowercase + digit, 24+ chars, no URI-breaking symbols) for `MSSQL_SA_PASSWORD`, `DB_MIGRATION_PASSWORD`, `DB_APP_PASSWORD`, `REDIS_PASSWORD`, and 64-hex `JWT_SECRET`.
  - Writes `.env.lightsail` with `umask 077` (`chmod 600`).

- [ ] **Step 2: Create `deploy/lightsail/deploy.sh`, `deploy/lightsail/backup.sh`, and `deploy/lightsail/restore.sh`**

- `deploy.sh` (`set -euo pipefail`):
  - Supports `--check-only` (preflight validation without running Docker, enabling automated testing!).
  - Validates `.env.lightsail` exists, enforces `chmod 600`, checks `APP_ENV=production`, `ENABLE_API_DOCS=false`, rejects empty or placeholder values (`yourdomain.com`, `CHANGE_ME`, `example.com`) for `API_DOMAIN`, `APP_PUBLIC_URL`, `CORS_ORIGINS`, `ACME_EMAIL`, `JWT_SECRET`, `MSSQL_SA_PASSWORD`, `DB_MIGRATION_PASSWORD`, `DB_APP_PASSWORD`, `REDIS_PASSWORD`, verifies `JWT_SECRET` length >= 32 bytes and `DB_MIGRATION_PASSWORD != DB_APP_PASSWORD`.
  - Runs `docker compose --env-file .env.lightsail -f compose.yaml -f compose.lightsail.yaml -p riskdesk-prod up -d --build --wait --wait-timeout 420`.
  - Verifies internal API readiness and external `https://${API_DOMAIN}/ready`, then prunes dangling images.
- `backup.sh` (`set -euo pipefail`):
  - Reads `.env.lightsail`, runs SQL Server `BACKUP DATABASE [fin_distress] TO DISK = '/var/opt/mssql/backup/...' WITH CHECKSUM, INIT` (omitting `COMPRESSION` because SQL Server Express does not support native backup compression), copies `.bak` out to `deploy/lightsail/backups/<timestamp>/`, verifies non-empty file, compresses with `gzip` on the host, removes temp `.bak` inside container.
  - Archives `riskdesk-prod_model-artifacts` and `riskdesk-prod_reports-data` volumes to `.tar.gz`.
  - Sets `chmod 600` on backup files, deletes backup folders older than `${BACKUP_RETENTION_DAYS:-14}` days.
  - Optional off-host sync hook if `BACKUP_S3_URI` is set and `aws` CLI is installed.
- `restore.sh` (`set -euo pipefail`):
  - Takes backup directory path, requires explicit `--confirm` flag, stops `api`/`worker`/`beat`, copies `.bak` into `mssql`, restores database with `REPLACE`, and restarts stack.

- [ ] **Step 3: Create `docs/deploy-production.md` and link it from `README.md`**

- Write a clear, actionable Vietnamese runbook covering:
  1. Architecture diagram & resource budget (4 GB RAM / 2 vCPU Lightsail Singapore + Vercel `sin1`).
  2. AWS Lightsail Singapore instance setup (Ubuntu 24.04, Static IP, Lightsail Networking Firewall: 22/TCP restricted to admin IP if possible, 80/TCP, 443/TCP, 443/UDP).
  3. DNS configuration (`riskdesk.<domain>` → Vercel, `api.<domain>` → Lightsail Static IP).
  4. Server bootstrap (`setup-host.sh`), env generation (`generate-env.sh`), first deploy (`deploy.sh`), creating first Admin (`create_admin`), and installing daily backup cron (`0 2 * * *`).
  5. Vercel deployment steps (Root Directory `frontend`, Node `24.x`, Environment Variable `VITE_API_URL=https://api.<domain>`, custom domain).
  6. Post-Go-Live security & performance verification checklist (HTTPS/HSTS check, `/ready` check, `/docs` returns 404, login + rate-limit 429 test, PDF/Excel report download filename test, tightening `connect-src` in `frontend/vercel.json` to exact `https://api.<domain>`).
- Add a concise pointer in `README.md` under `## Triển khai production` linking to `docs/deploy-production.md`.

- [ ] **Step 4: Validate shell syntax, `generate-env.sh`, and `deploy.sh --check-only` guards**

Run inside `node:24.14.0-bookworm-slim` (has Linux `bash` + `openssl` + `python3` or use `riskdesk-backend-test` which has `bash` + `python3` + `openssl`!):
```powershell
docker run --rm -v "${PWD}:/workspace" -w /workspace riskdesk-backend-test bash -ec '
  for f in deploy/lightsail/*.sh; do bash -n "$f"; done
  tmp_env=$(mktemp)
  trap "rm -f $tmp_env" EXIT
  # 1) Placeholder env must fail preflight
  cp .env.lightsail.example "$tmp_env"
  chmod 600 "$tmp_env"
  if ENV_FILE="$tmp_env" bash deploy/lightsail/deploy.sh --check-only 2>/dev/null; then
    echo "FAIL: placeholder env should have been rejected"
    exit 1
  fi
  # 2) Generated env with real domains must pass preflight
  bash deploy/lightsail/generate-env.sh --force --output "$tmp_env" \
    --api-domain api.riskdesk-live.vn \
    --web-domain app.riskdesk-live.vn \
    --acme-email ops@riskdesk-live.vn
  ENV_FILE="$tmp_env" bash deploy/lightsail/deploy.sh --check-only
  echo "ALL SCRIPT CHECKS PASSED"
'
```
Expected: Exits 0 and prints `ALL SCRIPT CHECKS PASSED`.

- [ ] **Step 5: Run full verification suite across backend, frontend, and Compose**

Run:
```powershell
docker build --target test -f backend/Dockerfile -t riskdesk-backend-test .
docker run --rm -v "${PWD}:/workspace" -w /workspace/backend riskdesk-backend-test pytest tests/test_production_deploy.py tests/test_provision_lightsail.py tests/test_database_config.py tests/test_security_guards.py -k "not security_stack and not security_database" -v
docker run --rm -v "${PWD}/frontend:/app" -w /app node:24.14.0-bookworm-slim sh -c "npm test && npm run build"
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue frontend/dist
docker compose --env-file .env.lightsail.example -f compose.yaml -f compose.lightsail.yaml config --quiet
docker compose -f compose.yaml -f compose.override.yaml config --quiet
git status -s
```
Expected: All tests PASS (0 failed, 0 skipped), both Compose configs valid, no junk files left behind.

- [ ] **Step 6: Commit**

```bash
git add deploy/lightsail/ docs/deploy-production.md README.md
git commit -m "feat(deploy): add Lightsail setup, deploy, backup/restore scripts and production runbook"
```
