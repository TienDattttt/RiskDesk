"""Production deployment configuration and cross-origin security guards."""

from pathlib import Path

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
