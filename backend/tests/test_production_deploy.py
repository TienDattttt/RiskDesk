"""Production deployment configuration and cross-origin security guards."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _prod_settings(**overrides) -> Settings:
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
        exposed = {
            header.strip().lower()
            for header in actual.headers.get("access-control-expose-headers", "").split(",")
            if header.strip()
        }
        assert {"x-request-id", "content-disposition", "retry-after"}.issubset(exposed)

        disallowed = client.get("/health", headers={"Origin": "https://evil.example.com"})
        assert "access-control-allow-origin" not in disallowed.headers
    finally:
        client.close()


def test_compose_wires_enable_api_docs_and_smtp_env():
    compose = (REPO_ROOT / "compose.yaml").read_text(encoding="utf-8")
    for key in ("ENABLE_API_DOCS:", "APP_PUBLIC_URL:", "SMTP_HOST:", "TRUSTED_PROXIES:", "CORS_ORIGINS:"):
        assert key in compose


def test_vercel_config_enforces_security_and_cache_headers():
    config = json.loads((REPO_ROOT / "frontend/vercel.json").read_text(encoding="utf-8"))
    assert config["framework"] == "vite"
    assert config["buildCommand"] == "npm run build"
    assert config["outputDirectory"] == "dist"

    headers_by_source = {
        rule["source"]: {entry["key"].lower(): entry["value"] for entry in rule["headers"]}
        for rule in config["headers"]
    }

    global_headers = headers_by_source["/(.*)"]
    hsts = global_headers["strict-transport-security"]
    assert "max-age=63072000" in hsts
    assert "includeSubDomains" in hsts
    assert "preload" in hsts
    assert global_headers["x-content-type-options"] == "nosniff"
    assert global_headers["x-frame-options"] == "DENY"
    assert global_headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert global_headers["cross-origin-opener-policy"] == "same-origin"
    for blocked in ("camera=()", "microphone=()", "geolocation=()"):
        assert blocked in global_headers["permissions-policy"]

    csp = global_headers["content-security-policy"]
    for directive in (
        "default-src 'self'",
        "script-src 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "upgrade-insecure-requests",
    ):
        assert directive in csp
    assert "unsafe-eval" not in csp

    assets_cache = headers_by_source["/assets/(.*)"]["cache-control"]
    assert "immutable" in assets_cache
    assert "max-age=31536000" in assets_cache

    assert "no-cache" in headers_by_source["/"]["cache-control"]
    assert "no-cache" in headers_by_source["/index.html"]["cache-control"]


def test_caddyfile_enforces_https_headers_body_limit_and_api_allowlist():
    caddyfile = (REPO_ROOT / "deploy/lightsail/Caddyfile").read_text(encoding="utf-8")
    for required in (
        "{$API_DOMAIN}",
        "{$ACME_EMAIL}",
        "encode zstd gzip",
        "max_size 10MB",
        "Strict-Transport-Security",
        "X-Content-Type-Options",
        "X-Frame-Options",
        "Referrer-Policy",
        "-Server",
        "/api/*",
        "/health",
        "/ready",
        "reverse_proxy api:8000",
        "respond 404",
    ):
        assert required in caddyfile, f"Missing {required!r} in Caddyfile"


def test_lightsail_compose_hardening_and_secret_isolation():
    raw_compose = (REPO_ROOT / "compose.lightsail.yaml").read_text(encoding="utf-8")
    compose = yaml.safe_load(raw_compose)
    services = compose["services"]

    # SQL Server 2022 Express only, internal network only
    assert services["mssql"]["environment"]["MSSQL_PID"] == "Express"
    assert "ports" not in services["mssql"]

    # Authenticated non-evicting Redis, internal network only
    redis_cmd = " ".join(services["redis"]["command"])
    for flag in ("--requirepass", "--maxmemory-policy", "noeviction", "--appendonly"):
        assert flag in redis_cmd
    assert "ports" not in services["redis"]

    # Bundled Nginx frontend disabled via profile on Lightsail
    assert "bundled-web" in services["web"]["profiles"]

    # db-init runs least-privilege bootstrap before alembic
    db_init_cmd = " ".join(services["db-init"]["command"])
    assert "app.db.provision_lightsail" in db_init_cmd
    assert "alembic upgrade head" in db_init_cmd

    # MSSQL_SA_PASSWORD never leaked to runtime containers
    for runtime_service in ("api", "worker", "beat", "release-init", "caddy"):
        env_dump = json.dumps(services[runtime_service].get("environment", {}))
        assert "MSSQL_SA_PASSWORD" not in env_dump, f"SA password leaked to {runtime_service}"

    # Fixed Docker subnet for TRUSTED_PROXIES
    subnet = compose["networks"]["riskdesk-internal"]["ipam"]["config"][0]["subnet"]
    assert subnet == "172.28.0.0/24"

    # Memory limits and JSON log rotation on all long-running services
    for svc in ("caddy", "api", "worker", "beat", "mssql", "redis"):
        assert "mem_limit" in services[svc], f"Missing mem_limit on {svc}"
        assert services[svc]["logging"]["driver"] == "json-file", f"Missing log driver on {svc}"
        assert "max-size" in services[svc]["logging"]["options"], f"Missing log max-size on {svc}"
        assert "max-file" in services[svc]["logging"]["options"], f"Missing log max-file on {svc}"

    # Production template sanity
    env_example = (REPO_ROOT / ".env.lightsail.example").read_text(encoding="utf-8")
    for line in (
        "APP_ENV=production",
        "ENABLE_API_DOCS=false",
        'TRUSTED_PROXIES=\'["172.28.0.0/24"]\'',
    ):
        assert line in env_example


def test_lightsail_scripts_have_lf_endings_valid_bash_syntax_and_working_preflight_guards(tmp_path):
    scripts_dir = REPO_ROOT / "deploy/lightsail"
    scripts = sorted(scripts_dir.glob("*.sh"))
    assert len(scripts) == 5

    for asset in [*scripts, scripts_dir / "Caddyfile"]:
        assert b"\r" not in asset.read_bytes(), f"CRLF line ending found in {asset.name}"

    bash = shutil.which("bash")
    assert bash is not None, "bash is required in the Linux test container"

    for script in scripts:
        result = subprocess.run([bash, "-n", str(script)], capture_output=True, text=True)
        assert result.returncode == 0, f"{script.name}: {result.stderr}"

    # 1) Placeholder env must fail preflight
    placeholder_env = tmp_path / ".env.placeholder"
    placeholder_env.write_text((REPO_ROOT / ".env.lightsail.example").read_text(encoding="utf-8"), encoding="utf-8")
    placeholder_env.chmod(0o600)
    rejected_placeholder = subprocess.run(
        [bash, str(scripts_dir / "deploy.sh"), "--check-only", "--env-file", str(placeholder_env)],
        capture_output=True,
        text=True,
    )
    assert rejected_placeholder.returncode != 0
    assert "placeholder" in rejected_placeholder.stderr.lower()

    # 2) Generated env has mode 600 and passes preflight
    generated_env = tmp_path / ".env.generated"
    gen = subprocess.run(
        [
            bash,
            str(scripts_dir / "generate-env.sh"),
            "--force",
            "--output",
            str(generated_env),
            "--api-domain",
            "api.riskdesk-live.vn",
            "--web-domain",
            "app.riskdesk-live.vn",
            "--acme-email",
            "ops@riskdesk-live.vn",
        ],
        capture_output=True,
        text=True,
    )
    assert gen.returncode == 0, gen.stderr
    assert (os.stat(generated_env).st_mode & 0o777) == 0o600

    accepted = subprocess.run(
        [bash, str(scripts_dir / "deploy.sh"), "--check-only", "--env-file", str(generated_env)],
        capture_output=True,
        text=True,
    )
    assert accepted.returncode == 0, accepted.stderr

    # 3) Loose file permissions must fail preflight
    generated_env.chmod(0o644)
    rejected_perm = subprocess.run(
        [bash, str(scripts_dir / "deploy.sh"), "--check-only", "--env-file", str(generated_env)],
        capture_output=True,
        text=True,
    )
    assert rejected_perm.returncode != 0
    assert "chmod 600" in rejected_perm.stderr


def test_compose_override_enables_api_docs_by_default_while_prod_disables_it():
    prod_compose = yaml.safe_load((REPO_ROOT / "compose.yaml").read_text(encoding="utf-8"))
    override_compose = yaml.safe_load((REPO_ROOT / "compose.override.yaml").read_text(encoding="utf-8"))

    assert prod_compose["services"]["api"]["environment"]["ENABLE_API_DOCS"] == "${ENABLE_API_DOCS:-false}"
    assert override_compose["services"]["api"]["environment"]["ENABLE_API_DOCS"] == "${ENABLE_API_DOCS:-true}"


def test_setup_host_restore_and_runbook_fix_ubuntu24_fail2ban_recovery_and_cron_log():
    setup_host = (REPO_ROOT / "deploy/lightsail/setup-host.sh").read_text(encoding="utf-8")
    assert "python3-systemd" in setup_host
    assert "backend = systemd" in setup_host
    assert "systemctl restart fail2ban" in setup_host

    restore = (REPO_ROOT / "deploy/lightsail/restore.sh").read_text(encoding="utf-8")
    assert "up -d --wait mssql" in restore
    assert "run --rm --no-deps db-init" in restore

    runbook = (REPO_ROOT / "docs/deploy-production.md").read_text(encoding="utf-8")
    assert "/var/log/riskdesk-backup.log" not in runbook
    assert "/opt/riskdesk/deploy/lightsail/backups/backup.log" in runbook


def test_enable_self_registration_override_and_blank_fallback():
    assert _prod_settings().self_registration_enabled is False
    assert _prod_settings(enable_self_registration="").self_registration_enabled is False
    assert _prod_settings(enable_self_registration=True).self_registration_enabled is True
    assert _prod_settings(enable_self_registration=False).self_registration_enabled is False

    compose = (REPO_ROOT / "compose.yaml").read_text(encoding="utf-8")
    assert "ENABLE_SELF_REGISTRATION:" in compose


def test_github_actions_production_deploy_workflow_is_valid_and_hardened():
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows/deploy-production.yml").read_text(encoding="utf-8"))
    # PyYAML parses top-level YAML key `on:` as boolean True.
    triggers = workflow.get("on") or workflow.get(True)
    assert "push" not in triggers
    assert "workflow_dispatch" in triggers
    assert workflow["permissions"] == {"contents": "read", "actions": "read"}
    assert workflow["concurrency"]["cancel-in-progress"] is False
    job = workflow["jobs"]["release"]
    assert job["environment"] == "production"
    assert "github.ref == 'refs/heads/main'" in job["if"]
    assert "vars.PRODUCTION_RELEASE_ENABLED == 'true'" in job["if"]
    assert "inputs.backup_restore_verified" in job["if"]
    assert "inputs.writes_frozen_and_queue_drained" in job["if"]
    names = [step.get("name", "") for step in job["steps"]]
    assert names.index("Upgrade backend only after approval and successful preflight") < names.index("Deploy matching frontend after backend readiness")
    upgrade = (REPO_ROOT / "deploy/release/upgrade.sh").read_text(encoding="utf-8")
    assert "--no-deps --no-build --pull never" in upgrade
    assert "alembic upgrade" not in upgrade and "install_release" not in upgrade
    assert "image prune" not in upgrade
    vercel = json.loads((REPO_ROOT / "frontend/vercel.json").read_text(encoding="utf-8"))
    assert vercel["git"]["deploymentEnabled"]["main"] is False



def test_screening_report_allows_default_unfiltered_year_and_heading_wraps_cleanly():
    from pydantic import ValidationError
    from app.modules.reporting.schemas import ScreeningReportRequest
    from app.modules.screening.schemas import FilterRequest

    empty_year_filter = {"year": 2025, "logic": "AND", "conditions": {}}
    # Screening filter/saved-view still requires an explicit criterion.
    with pytest.raises(ValidationError):
        FilterRequest.model_validate(empty_year_filter)
    # Screening Excel report accepts default unfiltered year export.
    report_req = ScreeningReportRequest.model_validate({"filters": empty_year_filter})
    assert report_req.filters.year == 2025
    assert report_req.filters.conditions == {}

    css = (REPO_ROOT / "frontend/src/styles.css").read_text(encoding="utf-8")
    assert ".page-heading { display: flex; align-items: flex-end; justify-content: space-between; flex-wrap: wrap;" in css
    assert ".page-heading > div:first-child { flex: 1 1 320px; min-width: 0; }" in css
