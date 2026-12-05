# RiskDesk Production Cleanup & Deployment Design (Vercel + AWS Lightsail Singapore)

**Date:** 2026-12-06  
**Status:** Draft (pending user approval)  
**Target Architecture:** Frontend on Vercel (`sin1` Singapore edge) + All-in-One Backend/Data stack on AWS Lightsail Singapore (`ap-southeast-1`)

---

## 1. Intent & Why

RiskDesk is currently configured for local Docker Compose development (`compose.override.yaml` with `MSSQL_PID=Developer`, bundled Nginx frontend on `127.0.0.1:8080`, unauthenticated local Redis, and accumulated development logs/caches). The goal is to clean up development junk safely without disrupting CI or user documents, and package, harden, and automate the repository for a secure, high-performance production launch using:

- **Vercel** for the Vite + React SPA (`frontend/`)
- **AWS Lightsail Singapore** (single instance, recommended **4 GB RAM / 2 vCPU / 80 GB SSD**) for the complete backend & data plane (Caddy auto-HTTPS reverse proxy, FastAPI API, Celery worker, Celery beat, SQL Server 2022 Express, and authenticated Redis)

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
1. **Safe workspace cleanup (Group A only):** Remove confirmed development junk and build caches (`artifacts/bankruptcy-*.log`, `artifacts/openapi.json`, `artifacts/admin-role-only/`, `**/__pycache__/`, `frontend/dist/`) while keeping tracked CI/research files (`release/validation/`, `research/`, `ml_release/`, notebooks) and user thesis/report directories under `artifacts/` (`chapter3-riskdesk/`, `word-riskdesk/`, `rewrite-32-33/`, `rewrite-35/`) plus local `.env`.
2. **Production-ready Vercel frontend:** Add `frontend/vercel.json` with strict security headers, immutable caching for hashed `/assets/*`, `no-cache` for `index.html`, and Vite production bundle optimization (vendor chunk splitting) without breaking existing local Nginx or CI tests.
3. **Production-ready Lightsail Singapore backend stack:** Provide a dedicated Compose production overlay (`compose.lightsail.yaml`) + Caddy reverse proxy (`deploy/lightsail/Caddyfile`) + least-privilege SQL Server Express bootstrap + authenticated Redis + container hardening, resource limits, and log rotation.
4. **Cross-origin security & correctness:** Fix cross-origin CORS header exposure in `backend/app/main.py` (`Content-Disposition`, `Retry-After`) and preflight caching (`max_age=600`), ensure `ENABLE_API_DOCS` is wired in `compose.yaml`, and configure pinned Docker subnet + `TRUSTED_PROXIES` so `client_ip.py` resolves real client IPs accurately for Redis rate-limiting and audit logging.
5. **Operational readiness on Lightsail:** Provide repeatable server hardening, deployment, health-verification, and automated daily backup/restore scripts under `deploy/lightsail/`, plus a clear step-by-step production Go-Live runbook (`docs/deploy-production.md`).
6. **Zero regression on existing tests & CI:** Keep `compose.yaml` + `compose.override.yaml`, `frontend/nginx.conf`, and existing backend/frontend tests passing, and add automated unit tests covering the new production security & config guarantees.

### Non-Goals
- Migrating the database away from SQL Server (the backend explicitly requires `mssql+pyodbc` and `sp_getapplock`).
- Multi-node horizontal scaling, Kubernetes, Terraform/CloudFormation IaC, or AWS RDS/ElastiCache provisioning.
- Executing live deployment to the user's actual Vercel/AWS accounts (no credentials or live domains are provisioned by this task; all configs are parameterized via `.env.lightsail` / Vercel environment variables).
- Deleting tracked ML research/validation assets or user thesis directories.

### Anti-Goals (Failure Modes to Prevent)
- Running SQL Server `Developer` edition in production (licensing violation) or exposing SQL Server (`1433`) / Redis (`6379`) to the public internet.
- Running application/worker queries as SQL Server `sa` instead of least-privilege database principals.
- Allowing Redis key eviction (`allkeys-lru`), which could silently drop JWT revocation records (`auth:revoked:*`) or Celery tasks.
- Breaking cross-origin report downloads (`Content-Disposition`) or rate-limit UI hints (`Retry-After`) between Vercel and Lightsail.
- Leaving `frontend/vercel.json` with an unedited placeholder CSP that blocks API calls immediately on first deploy without clear guidance.
- Allowing Docker container logs or backups to exhaust Lightsail disk space.

---

## 3. Constraints

- **Database engine:** SQL Server 2022 (`mssql+pyodbc`, ODBC Driver 18, `linux/amd64` container). `MSSQL_PID=Express` is free for production, capped at 10 GB per database and ~1.4 GB buffer pool — sufficient for 693 HOSE/HNX companies and ~10k fiscal periods.
- **Compute footprint:** Single AWS Lightsail Singapore (`ap-southeast-1`) Ubuntu 24.04 LTS x86-64 instance, minimum **4 GB RAM / 2 vCPU** (with 2 GB swap configured for peak spikes).
- **Existing CI & tests:** `.github/workflows/ci.yml` runs `npm test` + `npm run build` on Node 24.14.0 and `backend/tests/run-real-data-e2e.ps1 -BackendRegression -BrowserE2E`. `backend/tests/test_security_guards.py` asserts exact security headers in `frontend/nginx.conf`. Local launcher scripts (`run.sh`, `run.ps1`, `run.cmd`) use `compose.yaml` + `compose.override.yaml`.
- **Uncommitted changes already in workspace:** `compose.yaml` and `.env.production.example` already contain staged/unstaged additions for `APP_PUBLIC_URL` and `SMTP_*` (Resend) — these must be preserved and incorporated cleanly.

---

## 4. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
| --- | --- | --- | --- |
| **A. Direct API Subdomain + Caddy Auto-HTTPS** | Vercel serves static SPA (`riskdesk.<domain>`) with `VITE_API_URL=https://api.<domain>`. Lightsail runs Caddy (auto Let's Encrypt HTTPS, HTTP/3, gzip/zstd) in front of FastAPI + Celery + SQL Server Express + Redis on a pinned Docker subnet. | Requires DNS A-record for `api.<domain>` and explicit `CORS_ORIGINS`. Zero Vercel proxy timeouts/body caps; accurate client IP rate limiting via `TRUSTED_PROXIES`; simple auto-renewing HTTPS. | **Selected** (by user) |
| **B. Same-Origin via Vercel Rewrites** | Frontend uses `/api/*`; Vercel proxies requests to Lightsail. | Avoids CORS, but hits Vercel 4.5 MB body limit, Hobby timeout limits on SHAP/PDF generation, extra bandwidth cost, and breaks IP-based rate limiting because Vercel egress IPs cannot be safely pinned in `TRUSTED_PROXIES`. | Rejected |
| **C. Direct API Subdomain + Nginx & Certbot** | Same routing as A, but Nginx + Certbot on Lightsail instead of Caddy. | Familiar stack, but adds manual certbot bootstrap, renewal hooks, and heavier TLS configuration compared to Caddy's automatic HTTPS. | Rejected |

---

## 5. Detailed Design

### 5.1 Workspace Cleanup (Group A)
Remove only confirmed development clutter:
- `artifacts/bankruptcy-e2e-final.log`
- `artifacts/bankruptcy-e2e-retry.log`
- `artifacts/bankruptcy-e2e.log`
- `artifacts/bankruptcy-final-build.log`
- `artifacts/bankruptcy-frontend.log`
- `artifacts/bankruptcy-regression.log`
- `artifacts/bankruptcy-web-build.log`
- `artifacts/openapi.json`
- `artifacts/admin-role-only/`
- `backend/app/modules/bankruptcy/__pycache__/`
- `research/bankruptcy/__pycache__/`
- `research/bankruptcy/tests/__pycache__/`
- `frontend/dist/`

Explicitly preserve:
- `artifacts/chapter3-riskdesk/`, `artifacts/word-riskdesk/`, `artifacts/rewrite-32-33/`, `artifacts/rewrite-35/`
- Local `.env` (remains gitignored)
- All tracked research/CI directories (`research/`, `release/validation/`, `ml_release/`, `*.ipynb`, `compose.override.yaml`, `compose.dev.yaml`, `run.*`)

Verify `.gitignore` covers production env files (`.env.lightsail`, `.env.production` are already matched by `.env.*`, verify backups/temp deploy artifacts like `deploy/lightsail/backups/` are ignored if created locally).

### 5.2 Backend Cross-Origin, Security & Configuration Updates
1. **`backend/app/main.py` (`CORSMiddleware`)**:
   - Update `expose_headers` from `[REQUEST_ID_HEADER]` to `[REQUEST_ID_HEADER, "Content-Disposition", "Retry-After"]` so cross-origin browsers on Vercel can read report download filenames (`fetchReport`) and rate-limit wait hints (`formatRetryAfter`).
   - Add `max_age=600` to cache CORS preflight `OPTIONS` responses for 10 minutes, cutting cross-origin latency in half on repeated API calls.
2. **`compose.yaml`**:
   - Preserve existing `APP_PUBLIC_URL` and `SMTP_*` additions.
   - Pass `ENABLE_API_DOCS: ${ENABLE_API_DOCS:-false}` inside `x-runtime-env` so the documented `.env.production.example` setting actually takes effect inside Docker Compose.
3. **Least-privilege SQL Server principal bootstrap (`backend/app/db/bootstrap_principals.py` or SQL script in `deploy/lightsail/`)**:
   - Decision (Builder's call — documented here): Implement a small, idempotent Python module `backend/app/db/provision_lightsail.py` (invoked only by `compose.lightsail.yaml`'s `db-init` service before `alembic upgrade head`, using `MSSQL_SA_PASSWORD` passed exclusively to `db-init`) that:
     1. Ensures database `${DATABASE_NAME:-fin_distress}` exists (reusing `ensure_database`).
     2. Creates or updates two SQL Server logins and database users with passwords from `DB_MIGRATION_PASSWORD` and `DB_APP_PASSWORD`:
        - `riskdesk_migrator`: member of `db_owner` on `fin_distress` (DDL + Alembic migrations; NOT server `sysadmin`).
        - `riskdesk_app`: member of `db_datareader` and `db_datawriter` on `fin_distress` (runtime CRUD for `api`, `worker`, `beat`, `release-init` — no DDL rights; `sp_getapplock` is executable by `public`).
   - Crucially, `MSSQL_SA_PASSWORD` is **never** passed to `api`, `worker`, `beat`, or `release-init` — only `db-init` (one-shot init container) and the `mssql` container receive it.
   - Wait: check if `release-init` needs DDL or only DML! Verify `backend/app/db/install_release.py` during implementation; if `release-init` only inserts/updates rows, `riskdesk_app` suffices.

### 5.3 Frontend Production Packaging for Vercel (`frontend/`)
1. **`frontend/vercel.json`**:
   - Framework/build configuration: `framework: "vite"`, `buildCommand: "npm run build"`, `outputDirectory: "dist"`.
   - Security headers on `/(.*)`:
     - `Strict-Transport-Security: max-age=63072000; includeSubDomains; preload`
     - `X-Content-Type-Options: nosniff`
     - `X-Frame-Options: DENY`
     - `Referrer-Policy: strict-origin-when-cross-origin`
     - `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()`
     - `Cross-Origin-Opener-Policy: same-origin`
     - `Content-Security-Policy`: `default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src 'self' https:; form-action 'self'; upgrade-insecure-requests`
       - *Note (agent call):* Defaulting `connect-src` to `'self' https:` prevents a guaranteed broken first deploy when `VITE_API_URL` is configured via Vercel Dashboard env vars, while keeping HTTPS-only enforcement and strict script/frame/object isolation. The Go-Live checklist explicitly instructs locking `connect-src` down to `'self' https://api.<your-domain>` once the custom API domain is finalized.
   - Cache headers:
     - `/assets/(.*)` → `Cache-Control: public, max-age=31536000, immutable`
     - `/index.html` and `/` → `Cache-Control: no-cache, must-revalidate`
   - Clean SPA routing: RiskDesk uses hash routing (`#/...`), and adding a safe fallback or preserving default static serving ensures direct visits never 404 unexpectedly. (No `/api/*` rewrite — direct API subdomain is used.)
2. **`frontend/vite.config.ts`**:
   - Add production `build` settings: `sourcemap: false` (never leak source maps to public production), target modern browsers, and vendor chunk splitting (`react`, `recharts`, `icons`, `refinitiv`) so vendor code stays cached across deploys. Verify compatibility with Vite 8 (`npm run build` + `npm test`).
3. **`frontend/.env.example`**:
   - Document `VITE_API_URL=https://api.yourdomain.com` for Vercel production builds (and empty string for same-origin Docker/dev).

### 5.4 AWS Lightsail Singapore Production Stack (`compose.lightsail.yaml` & `deploy/lightsail/`)
1. **Docker Compose overlay (`compose.lightsail.yaml`)**:
   - Designed to be invoked as: `docker compose --env-file .env.lightsail -f compose.yaml -f compose.lightsail.yaml -p riskdesk-prod up -d --build --wait`
   - **Pinned Docker network (`riskdesk-internal`)**: Fixed bridge subnet `172.28.0.0/24` so `TRUSTED_PROXIES='["172.28.0.0/24"]'` is deterministic and safe.
   - **Disable bundled `web` container**: Override `web` with `profiles: ["bundled-web"]` so Lightsail does not waste RAM on the local Nginx frontend container when Vercel hosts the frontend.
   - **Service `caddy`** (`caddy:2.9-alpine` pinned with digest or minor version):
     - Publishes only `80:80/tcp`, `443:443/tcp`, and `443:443/udp` (HTTP/3).
     - Mounts `./deploy/lightsail/Caddyfile:/etc/caddy/Caddyfile:ro` + named volumes `caddy-data` and `caddy-config`.
     - Reverse-proxies `/api/*`, `/health`, `/ready` to `api:8000`; returns `404` on all other paths (defense in depth against probing `/docs`, `/openapi.json`, etc.).
     - Enforces `request_body { max_size 10MB }`, `encode zstd gzip`, HSTS (`max-age=63072000; includeSubDomains; preload`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, strips `Server` header.
     - Automatically forwards client IP in `X-Forwarded-For` to `api:8000` over `riskdesk-internal`.
   - **Service `mssql`** (`mcr.microsoft.com/mssql/server:2022-latest` pinned to same digest as `compose.override.yaml`):
     - `platform: linux/amd64`, `MSSQL_PID: Express`, `MSSQL_MEMORY_LIMIT_MB: ${MSSQL_MEMORY_LIMIT_MB:-1400}` (leaves generous headroom on 4 GB RAM).
     - Internal Docker network ONLY (no `ports:`), persistent volume `mssql-data`, healthcheck via `sqlcmd`.
   - **Service `redis`** (`redis:7.4-alpine` pinned to same digest as `compose.override.yaml`):
     - Internal Docker network ONLY (no `ports:`).
     - Command: `redis-server --appendonly yes --requirepass ${REDIS_PASSWORD} --maxmemory 256mb --maxmemory-policy noeviction --save 900 1 --save 300 10`
     - `noeviction` guarantees JWT revocation keys and Celery queues are never silently evicted.
     - Authenticated healthcheck (`REDISCLI_AUTH=... redis-cli ping`).
   - **Service `db-init`**:
     - Runs `python -m app.db.provision_lightsail && alembic upgrade head` (creates DB + least-privilege `riskdesk_migrator` & `riskdesk_app` logins/users, then runs Alembic as `riskdesk_migrator`).
   - **Service `api`**:
     - Runs Uvicorn with `--workers ${UVICORN_WORKERS:-2} --limit-concurrency 100 --timeout-keep-alive 5 --no-access-log --no-proxy-headers`.
     - Connects as `riskdesk_app` with `Encrypt=yes&TrustServerCertificate=yes` over the isolated Docker network.
     - Memory limit `1024m`, `no-new-privileges:true`, `cap_drop: ["ALL"]`, JSON log rotation (`10m` x 5).
   - **Service `worker`**:
     - Celery worker `--concurrency=${CELERY_CONCURRENCY:-2} --max-tasks-per-child=200 --max-memory-per-child=350000` (prevents matplotlib/SHAP memory creep over weeks of uptime!).
     - Memory limit `900m`, `no-new-privileges:true`, `cap_drop: ["ALL"]`, JSON log rotation.
   - **Service `beat`**:
     - Single instance, memory limit `256m`, `no-new-privileges:true`, `cap_drop: ["ALL"]`, JSON log rotation.
   - **Resource budget check on 4 GB RAM Lightsail (+ 2 GB swap)**:
     - SQL Server Express: `1400 MB` cap (~1.5 GB container limit)
     - API (2 uvicorn workers): `1024 MB` limit (~500–650 MB typical RSS)
     - Celery worker (2 concurrency): `900 MB` limit (~400–550 MB typical RSS)
     - Redis: `256 MB` maxmemory (`320 MB` container limit)
     - Beat: `256 MB` limit (~100 MB typical RSS)
     - Caddy: `128 MB` limit (~30 MB typical RSS)
     - Total typical steady-state RSS: ~2.1–2.4 GB on a 4 GB instance, with 2 GB swap buffer for peak batch scoring/SHAP bursts.
2. **Environment template (`.env.lightsail.example`)**:
   - All required variables clearly documented with secure defaults (`APP_ENV=production`, `ENABLE_API_DOCS=false`, `API_DOMAIN=api.yourdomain.com`, `ACME_EMAIL=...`, `APP_PUBLIC_URL=https://riskdesk.yourdomain.com`, `CORS_ORIGINS='["https://riskdesk.yourdomain.com"]'`, `TRUSTED_PROXIES='["172.28.0.0/24"]'`, `MSSQL_SA_PASSWORD`, `DB_MIGRATION_PASSWORD`, `DB_APP_PASSWORD`, `REDIS_PASSWORD`, `JWT_SECRET`, SMTP/Resend settings).
   - Helper script `deploy/lightsail/generate-env.sh` to generate `.env.lightsail` with cryptographically strong random passwords/JWT secret (`chmod 600`), URL-safe characters (avoiding SQL/Redis URI encoding pitfalls!).
3. **Server setup, deploy & backup scripts (`deploy/lightsail/`)**:
   - `setup-host.sh`: Ubuntu 24.04 Lightsail bootstrap — installs Docker Engine + Compose plugin, configures 2 GB swapfile (with `vm.swappiness=10`), configures UFW firewall (deny incoming, allow OpenSSH + 80/tcp + 443/tcp + 443/udp), enables `fail2ban` for SSH, enables unattended security upgrades, sets Docker daemon default log rotation.
   - `deploy.sh`: Safe deployment script — validates `.env.lightsail` permissions (`600`) & required secrets (rejects placeholder values), builds images, runs `db-init` → `release-init` → `api`/`worker`/`beat`/`caddy` with `--wait`, verifies `https://${API_DOMAIN}/ready` (or local `api` health), prunes old dangling Docker images.
   - `backup.sh`: Automated daily backup script (cron-ready) — triggers hot SQL Server `BACKUP DATABASE [fin_distress] TO DISK` inside `mssql` container, copies `.bak` out, tars `model-artifacts` and `reports-data` Docker volumes, compresses with `gzip`, sets `chmod 600`, retains last 14 days (prunes older backups to protect disk space), optional S3/rclone sync hook.
   - `restore.sh`: Documented SQL Server `.bak` restore script for disaster recovery testing.
4. **Production Go-Live Runbook (`docs/deploy-production.md`)**:
   - End-to-end Vietnamese + technical checklist covering:
     1. AWS Lightsail Singapore instance creation (4 GB / 2 vCPU, Ubuntu 24.04, Static IP, Lightsail Networking Firewall ports 22/80/443).
     2. DNS records (`riskdesk.<domain>` → Vercel, `api.<domain>` → Lightsail Static IP).
     3. Lightsail host hardening (`setup-host.sh`), `.env.lightsail` secret generation (`generate-env.sh`), first deploy (`deploy.sh`), creating first Admin account (`create_admin`), installing daily backup cron.
     4. Vercel project import (`Root Directory: frontend`, `VITE_API_URL=https://api.<domain>`, Node 24, region `sin1` note).
     5. Post-deploy verification checklist (`/ready`, HTTPS TLS grade, CORS headers, rate limit 429 test, login/admin test, PDF/Excel download filename test, CSP lock-down step).

---

## 6. Verification Plan (High-Level)

- **Automated tests**:
  - New backend pytest tests verifying:
    - `CORSMiddleware` exposes `X-Request-ID`, `Content-Disposition`, `Retry-After` and sets `Access-Control-Max-Age` on preflight requests.
    - `compose.yaml` wires `ENABLE_API_DOCS`, `APP_PUBLIC_URL`, `SMTP_*`.
    - `frontend/vercel.json` contains required security headers (`HSTS`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy` without `unsafe-eval`), immutable `/assets/` cache, and `no-cache` for HTML.
    - `deploy/lightsail/Caddyfile` enforces HTTPS, body limit, security headers, and blocks non-API paths.
    - `backend/app/db/provision_lightsail.py` SQL generation/validation logic (unit-tested safely without needing live MSSQL, plus syntax/import checks).
  - Existing backend config/security tests (`pytest backend/tests/test_database_config.py backend/tests/test_security_guards.py -k "not security_stack and not security_database"` or full test suite if Docker/MSSQL available).
  - Existing frontend tests & build: `npm test` (zero skipped) and `npm run build` (verify vendor chunk splitting works on Vite 8).
- **Config validation**:
  - `docker compose --env-file .env.lightsail.example -f compose.yaml -f compose.lightsail.yaml config` (with temporary dummy env vars) to validate Compose YAML merge, network subnet, volumes, and `web` exclusion.
  - `bash -n` (or shell syntax validation) on all `deploy/lightsail/*.sh` scripts.
  - Verify `git status` is clean of Group A junk and Group B thesis artifacts are untouched.

---

## 7. Left to the Builder (Implementation Details)

- Exact Vite 8 chunking syntax (`build.rollupOptions.output.manualChunks` or Rolldown equivalent verified against installed Vite 8.0.0).
- Exact Caddy Docker image tag/digest and Caddyfile matcher syntax verified cleanly.
- Exact `release-init` DB permissions check (`backend/app/db/install_release.py`) to confirm whether `release-init` runs under `riskdesk_app` or `riskdesk_migrator`.
- Exact URL construction for `DATABASE_URL` / `MIGRATION_DATABASE_URL` / `REDIS_URL` in `compose.lightsail.yaml` so password characters never break ODBC/Redis parsing.
