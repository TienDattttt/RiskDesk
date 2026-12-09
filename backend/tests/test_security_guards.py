"""Deployment settings and public documentation exposure (no service doubles)."""

import hashlib
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from shutil import copyfile
from threading import RLock
from time import monotonic, sleep
from uuid import uuid4

import joblib
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from alembic import command
from alembic.config import Config
from openpyxl import load_workbook
from redis import Redis
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from starlette.datastructures import State

from app.core.config import Settings
from app.core.security import hash_password
from app.db.session import create_database_engine
from app.modules.audit.models import AuditLog
from app.modules.bankruptcy.service import load_release
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import ModelArtifactError, load_registered_model
from app.modules.model_versions.runtime import activate_model, cached_model
from app.modules.users.models import User

SECURITY_REDIS_TEST_URL = os.getenv("REDIS_TEST_URL")
LIMITER_PREFIX = "riskdesk:ratelimit:"
RELEASE_MODEL = Path(__file__).resolve().parents[2] / "release/runtime/financial_distress_model.joblib"


@pytest.fixture(autouse=True)
def isolated_settings_environment(tmp_path):
    # No dotenv files or inherited deployment settings may influence these tests.
    names = {name.upper() for name in Settings.model_fields} | {"APP_ENV", "MODEL_EXPECTED_SHA256"}
    saved = {name: value for name, value in os.environ.items() if name.upper() in names}
    original_directory = os.getcwd()
    for name in saved:
        del os.environ[name]
    os.chdir(tmp_path)
    try:
        yield
    finally:
        for name in list(os.environ):
            if name.upper() in names:
                del os.environ[name]
        os.environ.update(saved)
        os.chdir(original_directory)


def deployment_environment(name="APP_ENV", environment="production"):
    os.environ.update({
        name: environment,
        "DATABASE_URL": "mssql+pyodbc://db:1433/security_test?driver=ODBC+Driver+18+for+SQL+Server",
        "REDIS_URL": "redis://cache:6379/0",
        "JWT_SECRET": "security-test-key-32-bytes-long!!x",
    })


@pytest.mark.parametrize("alias", ["ENV", "APP_ENV"])
@pytest.mark.parametrize("environment", ["staging", "production"])
def test_deployment_alias_disables_registration(alias, environment):
    deployment_environment(alias, environment)
    settings = Settings(_env_file=None)
    assert settings.env == environment
    assert settings.self_registration_enabled is False


@pytest.mark.parametrize("missing", ["DATABASE_URL", "REDIS_URL", "JWT_SECRET"])
@pytest.mark.parametrize("environment", ["staging", "production"])
def test_app_env_requires_explicit_deployment_values(missing, environment):
    deployment_environment(environment=environment)
    del os.environ[missing]
    with pytest.raises(ValidationError, match=missing):
        Settings(_env_file=None)


@pytest.mark.parametrize("blank", ["DATABASE_URL", "REDIS_URL", "JWT_SECRET"])
@pytest.mark.parametrize("value", ["", "   "])
def test_deployment_rejects_blank_required_values(blank, value):
    deployment_environment()
    os.environ[blank] = value
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("secret", ["x" * 31, "é" * 15])
def test_app_env_rejects_jwt_secret_below_32_utf8_bytes(secret):
    deployment_environment()
    os.environ["JWT_SECRET"] = secret
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None)


def test_deployment_accepts_32_utf8_byte_jwt_secret():
    deployment_environment()
    os.environ["JWT_SECRET"] = "é" * 16
    settings = Settings(_env_file=None)
    assert settings.env == "production"
    assert settings.jwt_secret.get_secret_value() == "é" * 16


def test_app_env_rejects_wildcard_among_cors_origins():
    deployment_environment()
    os.environ["CORS_ORIGINS"] = '["https://riskdesk.example", "*"]'
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(_env_file=None)


@pytest.mark.parametrize("environment, override, visible", [
    ("production", None, False),
    ("staging", None, False),
    ("development", None, True),
    ("test", None, True),
    ("production", "true", True),
    ("staging", "true", True),
    ("development", "false", False),
    ("test", "false", False),
])
def test_documentation_routes_follow_environment_and_explicit_flag(environment, override, visible):
    deployment_environment(environment=environment)
    if override is not None:
        os.environ["ENABLE_API_DOCS"] = override
    from app.main import create_app

    # Public docs are generated at app construction and never use the service
    # lifespan, DB, Redis or authentication dependencies. Exercise the real ASGI
    # routing and middleware without opening service connections.
    client = TestClient(create_app(Settings(_env_file=None)))
    try:
        for path in ("/docs", "/redoc", "/openapi.json"):
            response = client.get(path)
            assert response.status_code == (200 if visible else 404), path
            if visible and path == "/openapi.json":
                assert response.json()["info"]["title"] == "Financial Distress API"
                assert "/api/v1/auth/login" in response.json()["paths"]
            elif visible:
                assert "Financial Distress API" in response.text
            else:
                assert "swagger-ui" not in response.text
    finally:
        client.close()


def test_field_name_constructor_remains_supported():
    settings = Settings(_env_file=None, env="test")
    assert settings.env == "test"


@pytest.fixture(scope="module")
def security_database(sql_server_url):
    """Own a new database; migrate every published revision, never reuse app data."""
    name = f"security_t005_{uuid4().hex}"
    administrator = create_database_engine(sql_server_url.set(database="master"), pooled=False)
    with administrator.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f"CREATE DATABASE [{name}]"))
    engine = create_database_engine(sql_server_url.set(database=name))
    try:
        configuration = Config(Path(__file__).resolve().parents[1] / "alembic.ini")
        configuration.attributes["database_url"] = engine.url
        command.upgrade(configuration, "head")
        with Session(engine) as session, session.begin():
            for role in ("admin", "analyst", "viewer"):
                session.add(User(
                    email=f"{role}@security.test", full_name=f"Security {role}", role=role,
                    hashed_password=hash_password("security-fixture-password"),
                ))
        yield engine
    finally:
        engine.dispose()
        try:
            with administrator.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
                connection.execute(text(f"ALTER DATABASE [{name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE"))
                connection.execute(text(f"DROP DATABASE [{name}]"))
        finally:
            administrator.dispose()


@pytest.fixture
def security_stack(security_database, tmp_path):
    assert SECURITY_REDIS_TEST_URL, "REDIS_TEST_URL must identify an isolated test Redis database"
    redis = Redis.from_url(SECURITY_REDIS_TEST_URL, decode_responses=True)
    if int(redis.connection_pool.connection_kwargs["db"]) < 1:
        redis.close()
        pytest.fail("REDIS_TEST_URL must not target DB0")
    try:
        assert redis.ping()
        for key in redis.scan_iter(match=f"{LIMITER_PREFIX}*"):
            redis.delete(key)
        assert RELEASE_MODEL.is_file()
        settings = Settings(
            _env_file=None, env="test", database_url=security_database.url.render_as_string(hide_password=False),
            redis_url=SECURITY_REDIS_TEST_URL, model_path=RELEASE_MODEL,
            jwt_secret="security-test-real-jwt-secret-at-least-32-bytes",
            reports_storage_path=tmp_path / "reports",
        )
        from app.main import create_app
        with TestClient(create_app(settings), client=("198.51.100.10", 50000)) as client:
            assert client.app.state.model is not None
            assert len(client.app.state.model.feature_names) > 2
            yield client, redis
    finally:
        try:
            for key in redis.scan_iter(match=f"{LIMITER_PREFIX}*"):
                redis.delete(key)
        finally:
            redis.close()


def security_login(client, role="analyst"):
    response = client.post("/api/v1/auth/login", json={
        "email": f"{role}@security.test", "password": "security-fixture-password",
    })
    assert response.status_code == 200, response.text
    assert response.json()["user_info"]["role"] == role
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_login_ip_limit_ignores_spoofed_forwarding_headers_and_records_audit(security_stack):
    client, redis = security_stack
    for index in range(10):
        response = client.post("/api/v1/auth/login", json={
            "email": f"unknown{index}@security.test", "password": "incorrect-password",
        }, headers={"X-Forwarded-For": f"192.0.2.{index}"})
        assert response.status_code == 401, response.text
    response = client.post("/api/v1/auth/login", json={
        "email": "eleventh@security.test", "password": "incorrect-password",
    }, headers={"X-Request-ID": "t005-login-limited"})
    assert response.status_code == 429
    assert 1 <= int(response.headers["Retry-After"]) <= 60
    assert response.json()["detail"] == "Too many requests"
    with client.app.state.session_factory() as session:
        log = session.scalar(select(AuditLog).where(AuditLog.request_id == "t005-login-limited"))
        assert log is not None
        assert '"status_code": 429' in log.payload
    assert all(0 < redis.pttl(key) <= 60000 for key in redis.scan_iter(match=f"{LIMITER_PREFIX}*"))


def test_login_email_limit_normalizes_case_and_scopes_to_client_ip(security_stack):
    client, redis = security_stack
    same_ip = TestClient(client.app, client=("198.51.100.20", 50000))
    try:
        for index in range(6):
            response = same_ip.post("/api/v1/auth/login", json={
                "email": " Analyst@Security.Test " if index % 2 else "analyst@security.test",
                "password": "incorrect-password",
            })
            assert response.status_code == (401 if index < 5 else 429), response.text
    finally:
        same_ip.close()
    other_ip = TestClient(client.app, client=("198.51.100.99", 50000))
    try:
        other_response = other_ip.post("/api/v1/auth/login", json={
            "email": "analyst@security.test",
            "password": "incorrect-password",
        })
        assert other_response.status_code == 401
    finally:
        other_ip.close()
    keys = list(redis.scan_iter(match=f"{LIMITER_PREFIX}*"))
    assert keys
    assert all("analyst" not in key and "@" not in key for key in keys)
    assert 1 <= int(response.headers["Retry-After"]) <= 60


def test_login_concurrent_requests_share_atomic_ip_window(security_stack):
    client, redis = security_stack
    def attempt(index):
        concurrent_client = TestClient(client.app, client=("203.0.113.30", 50000))
        try:
            return concurrent_client.post("/api/v1/auth/login", json={
                "email": f"parallel{index}@security.test", "password": "incorrect-password",
            }).status_code
        finally:
            concurrent_client.close()
    with ThreadPoolExecutor(max_workers=10) as executor:
        statuses = list(executor.map(attempt, range(20)))
    assert statuses.count(401) == 10
    assert statuses.count(429) == 10
    assert all(0 < redis.pttl(key) <= 60000 for key in redis.scan_iter(match=f"{LIMITER_PREFIX}*"))


def test_login_rate_window_expires_and_does_not_refresh_on_denial(security_stack):
    client, redis = security_stack
    credentials = {"email": "expiry@security.test", "password": "incorrect-password"}
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json=credentials).status_code == 401
    assert client.post("/api/v1/auth/login", json=credentials).status_code == 429
    keys = list(redis.scan_iter(match=f"{LIMITER_PREFIX}*"))
    assert keys
    for key in keys:
        redis.pexpire(key, 1500)
    denied = client.post("/api/v1/auth/login", json=credentials)
    assert denied.status_code == 429
    assert int(denied.headers["Retry-After"]) in (1, 2)
    assert all(0 < redis.pttl(key) <= 1500 for key in keys)
    deadline = monotonic() + 3
    while any(redis.exists(key) for key in keys) and monotonic() < deadline:
        sleep(0.05)
    assert all(not redis.exists(key) for key in keys)
    assert client.post("/api/v1/auth/login", json=credentials).status_code == 401


def test_registration_limit_counts_real_registrations(security_stack):
    client, _ = security_stack
    for index in range(6):
        response = client.post("/api/v1/auth/register", json={
            "email": f"registered-{uuid4().hex}@security.test", "full_name": "Security user",
            "password": "security-fixture-password",
        })
        assert response.status_code == (201 if index < 5 else 429), response.text
        if index < 5:
            assert response.json()["user_info"]["role"] == "analyst"
        else:
            assert 1 <= int(response.headers["Retry-After"]) <= 60


@pytest.mark.parametrize("target, body", [
    ("/company/ZZZZ", None), ("/watchlist/2147483647", None),
    ("/screening", {"filters": {"year": 2025, "exchange": "HOSE", "conditions": {}}}),
])
def test_report_post_routes_share_per_user_budget(security_stack, target, body):
    client, _ = security_stack
    headers = security_login(client)
    for _ in range(10):
        missing = client.post("/api/v1/reports/company/ZZZZ", headers=headers)
        assert missing.status_code == 404, missing.text
    limited = client.post(f"/api/v1/reports{target}", headers=headers, json=body)
    assert limited.status_code == 429, limited.text
    assert 1 <= int(limited.headers["Retry-After"]) <= 60
    other = security_login(client, "viewer")
    assert client.post("/api/v1/reports/company/ZZZZ", headers=other).status_code == 404
    assert client.get("/api/v1/reports", headers=headers).status_code == 200


def test_report_under_budget_creates_a_real_downloadable_workbook(security_stack):
    client, _ = security_stack
    headers = security_login(client)
    created = client.post("/api/v1/reports/screening", headers=headers, json={
        "filters": {"year": 2025, "exchange": "HOSE", "conditions": {}},
    })
    assert created.status_code == 201, created.text
    downloaded = client.get(created.json()["download_url"], headers=headers)
    assert downloaded.status_code == 200
    workbook = load_workbook(BytesIO(downloaded.content), read_only=True)
    try:
        assert next(workbook.active.values)[:3] == ("Ticker", "Company", "Exchange")
    finally:
        workbook.close()


@pytest.mark.parametrize("size", [0, 201])
def test_batch_bounds_return_clean_422(security_stack, size):
    client, _ = security_stack
    headers = security_login(client)
    features = {name: 0.5 for name in client.app.state.model.feature_names}
    response = client.post("/api/v1/inference/predict/batch", headers=headers, json=[{"features": features}] * size)
    assert response.status_code == 422, response.text
    assert response.json()["detail"][0]["location"] == ["body"]
    assert "pydantic" not in response.text.lower()


def test_batch_accepts_200_rows_using_the_released_model(security_stack):
    client, _ = security_stack
    headers = security_login(client)
    features = {name: 0.5 for name in client.app.state.model.feature_names}
    item = {"features": features}
    single = client.post("/api/v1/inference/predict", headers=headers, json=item)
    assert single.status_code == 200, single.text
    response = client.post("/api/v1/inference/predict/batch", headers=headers, json=[item] * 200)
    assert response.status_code == 200, response.text
    assert len(response.json()) == 200
    assert all(row == single.json() for row in response.json())
    assert 0 <= response.json()[0]["score"] <= 1


def test_redis_outage_fails_closed_on_auth_and_blocks_unverified_sessions(security_stack, capsys):
    client, _ = security_stack
    valid_headers = security_login(client)
    from app.main import create_app
    unavailable = client.app.state.settings.model_copy(update={"redis_url": "redis://127.0.0.1:1/1"})
    with TestClient(create_app(unavailable)) as outage:
        login_res = outage.post("/api/v1/auth/login", json={
            "email": "analyst@security.test", "password": "security-fixture-password",
        })
        assert login_res.status_code == 503
        records = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")]
        warning = [record for record in records if record.get("logger") == "app.core.rate_limit"]
        assert warning
        assert all(record["level"] == "WARNING" for record in warning)
        assert all("analyst" not in json.dumps(record) and "@" not in json.dumps(record) for record in warning)
        assert all("exception" not in record and "redis://" not in json.dumps(record) for record in warning)
        assert outage.get("/health").json() == {"status": "ok"}
        session = outage.get("/api/v1/auth/me", headers=valid_headers)
        assert session.status_code == 503
        assert session.json()["detail"] == "Session verification is temporarily unavailable"


def test_nginx_security_headers_survive_location_header_inheritance():
    source = (Path(__file__).resolve().parents[2] / "frontend/nginx.conf").read_text(encoding="utf-8")
    protected_blocks = []
    for match in re.finditer(r"(server|location\s+[^{}]+)\s*\{([^{}]*)", source):
        block, body = match.groups()
        # Nginx inherits server headers only when a location declares none.
        if block == "server" or "add_header " in body:
            protected_blocks.append(body)
    assert len(protected_blocks) == 3
    for body in protected_blocks:
        for name, value in (
            ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
            ("Referrer-Policy", "strict-origin-when-cross-origin"),
        ):
            assert f'add_header {name} "{value}" always;' in body
        policy = re.search(r'add_header Content-Security-Policy "([^"]+)" always;', body)
        assert policy is not None
        for directive in ("default-src 'self'", "script-src 'self'", "object-src 'none'", "frame-ancestors 'none'"):
            assert directive in policy.group(1)
        assert "unsafe-eval" not in policy.group(1)


@pytest.fixture
def artifact_load_calls():
    """Observe verification and deserialization without replacing either function."""
    checksummed, deserialized = [], []

    def record(frame, event, _arg):
        if event == "call":
            if frame.f_code is hashlib.file_digest.__code__:
                checksummed.append(frame.f_locals["fileobj"])
            elif frame.f_code is joblib.load.__code__:
                deserialized.append(frame.f_locals["filename"])

    previous = sys.getprofile()
    sys.setprofile(record)
    try:
        yield checksummed, deserialized
    finally:
        sys.setprofile(previous)


@pytest.fixture
def bootstrap_artifact(tmp_path):
    path = tmp_path / "model.joblib"
    copyfile(RELEASE_MODEL, path)
    release_manifest = RELEASE_MODEL.with_name("checksums.sha256").read_text(encoding="utf-8")
    digest = next(line.split()[0] for line in release_manifest.splitlines()
                  if line.endswith(f"  release/runtime/{RELEASE_MODEL.name}"))
    path.with_name("checksums.sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return path, digest


def bootstrap_state(path):
    return State({
        "settings": Settings(_env_file=None, env="test", model_path=path),
        "bootstrap_model": None, "model": None, "active_model_version": None,
        "models": {}, "model_lock": RLock(),
    })


def test_tampered_bootstrap_artifact_is_rejected_before_deserialization(bootstrap_artifact, artifact_load_calls):
    path, _ = bootstrap_artifact
    with path.open("r+b") as artifact:
        first_byte = artifact.read(1)
        assert first_byte
        artifact.seek(0)
        artifact.write(bytes([first_byte[0] ^ 1]))

    state = bootstrap_state(path)
    assert activate_model(state, None) is None
    assert state.bootstrap_model is None
    _, deserialized = artifact_load_calls
    assert deserialized == []


def test_bootstrap_requires_a_trusted_checksum_source(bootstrap_artifact, artifact_load_calls):
    path, _ = bootstrap_artifact
    path.with_name("checksums.sha256").unlink()

    assert activate_model(bootstrap_state(path), None) is None
    _, deserialized = artifact_load_calls
    assert deserialized == []


def test_bootstrap_uses_the_explicit_environment_checksum(bootstrap_artifact, artifact_load_calls):
    path, digest = bootstrap_artifact
    path.with_name("checksums.sha256").unlink()
    os.environ["MODEL_EXPECTED_SHA256"] = digest

    model = activate_model(bootstrap_state(path), None)
    assert model is not None
    assert model.artifact_sha256 == digest
    checksummed, deserialized = artifact_load_calls
    verified, = checksummed
    loaded, = deserialized
    assert loaded is verified


@pytest.mark.parametrize("expected", ["", "NOT-A-SHA256", "0" * 64])
def test_invalid_environment_checksum_is_rejected_even_with_manifest(
    bootstrap_artifact, artifact_load_calls, expected,
):
    path, _ = bootstrap_artifact
    os.environ["MODEL_EXPECTED_SHA256"] = expected

    assert activate_model(bootstrap_state(path), None) is None
    _, deserialized = artifact_load_calls
    assert deserialized == []


@pytest.mark.parametrize("expected", [None, "", "NOT-A-SHA256"])
def test_invalid_registry_checksum_is_rejected_before_deserialization(
    bootstrap_artifact, artifact_load_calls, expected,
):
    path, _ = bootstrap_artifact
    version = ModelVersion(version="test-version", artifact_path=path.name, artifact_sha256=expected)

    with pytest.raises(ModelArtifactError):
        load_registered_model(version, bootstrap_state(path).settings)
    checksummed, deserialized = artifact_load_calls
    assert not checksummed
    assert not deserialized


def test_missing_registry_checksum_invalidates_cached_model(bootstrap_artifact):
    path, digest = bootstrap_artifact
    state = bootstrap_state(path)
    model = activate_model(state, None)
    assert model is not None
    version = ModelVersion(id=1, artifact_sha256=digest)
    state.models[version.id] = model
    assert cached_model(state, version) is model

    version.artifact_sha256 = None
    assert activate_model(state, version) is None
    assert state.model is None


def test_bankruptcy_deserializes_the_verified_file_handle(artifact_load_calls):
    model = load_release(RELEASE_MODEL.parents[1] / "bankruptcy")

    assert model.metadata["model_version"]
    checksummed, deserialized = artifact_load_calls
    assert len(checksummed) == len(deserialized) == 1
    assert deserialized[0] is checksummed[0]
