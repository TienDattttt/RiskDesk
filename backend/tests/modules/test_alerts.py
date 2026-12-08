from datetime import date, datetime, timedelta
from uuid import uuid4
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import Settings
from app.main import create_app
from app.modules.alerts.models import Alert, AlertRule
from app.modules.companies.models import Company
from app.modules.scores.models import Score
from app.modules.users.models import User
from app.modules.watchlist.models import Watchlist, WatchlistItem


@pytest.fixture(scope="module")
def t008_database(sql_server_url):
    """A newly migrated SQL Server database, independent of other tasks."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text
    from app.db.session import create_database_engine
    name = f"audit_t008_{uuid4().hex}"
    administrator = create_database_engine(sql_server_url.set(database="master"), pooled=False)
    with administrator.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f"CREATE DATABASE [{name}]"))
    engine = create_database_engine(sql_server_url.set(database=name))
    try:
        config = Config(Path(__file__).resolve().parents[2] / "alembic.ini")
        config.attributes["database_url"] = engine.url
        command.upgrade(config, "head")
        yield engine
    finally:
        engine.dispose()
        with administrator.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text(f"ALTER DATABASE [{name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE"))
            connection.execute(text(f"DROP DATABASE [{name}]"))
        administrator.dispose()


@pytest.fixture
def t008_stack(t008_database, tmp_path):
    from redis import Redis
    from app.core.security import hash_password
    redis_url = os.environ["REDIS_TEST_URL"]
    with Redis.from_url(redis_url) as redis:
        assert int(redis.connection_pool.connection_kwargs["db"]) >= 1
        assert redis.ping()
        for key in redis.scan_iter(match="riskdesk:ratelimit:*"):
            redis.delete(key)
        settings = Settings(
            _env_file=None, env="test", database_url=t008_database.url.render_as_string(hide_password=False),
            redis_url=redis_url, jwt_secret="t008-isolated-integration-signing-secret",
            model_path=Path(__file__).resolve().parents[3] / "release/runtime/financial_distress_model.joblib",
            reports_storage_path=tmp_path / "reports",
        )
        with TestClient(create_app(settings), client=("198.51.100.8", 50000), raise_server_exceptions=False) as client:
            accounts = {}
            with client.app.state.session_factory.begin() as session:
                for role in ("analyst", "viewer", "admin"):
                    user = User(email=f"{uuid4().hex}@t008.test", role=role, full_name=role,
                                hashed_password=hash_password("t008-real-login-password"))
                    session.add(user)
                    session.flush()
                    accounts[role] = (user.id, user.email)
            headers = {}
            for role, (_, email) in accounts.items():
                response = client.post("/api/v1/auth/login", json={"email": email, "password": "t008-real-login-password"})
                assert response.status_code == 200, response.text
                headers[role] = {"Authorization": f"Bearer {response.json()['access_token']}"}
            try:
                yield client, headers, accounts
            finally:
                # The evaluator scans all active rules; each test owns distinct
                # accounts, and must retire their rules before the next test.
                from sqlalchemy import update
                with client.app.state.session_factory.begin() as session:
                    session.execute(update(AlertRule).where(AlertRule.owner_id.in_(
                        [account[0] for account in accounts.values()],
                    )).values(is_active=False))


def t008_events(client, request_id):
    from app.modules.audit.models import AuditLog
    with client.app.state.session_factory() as session:
        return [(row.action, row.entity_type, row.entity_id, json.loads(row.payload), row.user_id)
                for row in session.scalars(select(AuditLog).where(AuditLog.request_id == request_id))]


@pytest.mark.parametrize("proxy", ["*", "localhost", "999.1.1.1", "10.0.0.1/99", ""])
def test_t008_trusted_proxies_reject_non_ip_configuration(proxy):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Settings(_env_file=None, env="test", trusted_proxies=[proxy])


@pytest.mark.parametrize("peer,forwarded,trusted,expected", [
    ("198.51.100.8", "192.0.2.1", [], "198.51.100.8"),
    ("198.51.100.8", "192.0.2.1", ["10.0.0.0/8"], "198.51.100.8"),
    ("10.0.0.3", "192.0.2.1, 10.0.0.2", ["10.0.0.0/8"], "192.0.2.1"),
    ("10.0.0.3", "192.0.2.99, 198.51.100.1", ["10.0.0.0/8"], "198.51.100.1"),
    ("::1", "2001:db8::123", ["::1/128"], "2001:db8::123"),
    ("10.0.0.3", "bad, 192.0.2.1", ["10.0.0.0/8"], "192.0.2.1"),
    ("10.0.0.3", "192.0.2.1, bad", ["10.0.0.0/8"], "10.0.0.3"),
    ("10.0.0.3", "", ["10.0.0.0/8"], "10.0.0.3"),
])
def test_t008_client_ip_only_walks_configured_proxy_chain(peer, forwarded, trusted, expected):
    from starlette.requests import Request
    from app.core.client_ip import client_ip
    request = Request({"type": "http", "client": (peer, 50000),
                       "headers": [(b"x-forwarded-for", forwarded.encode())]})
    assert client_ip(request, trusted) == expected


def test_t008_alert_and_audit_roll_back_together(t008_stack):
    from sqlalchemy import text
    client, headers, _ = t008_stack
    rid = f"t008-rollback-{uuid4().hex}"
    name = f"rollback-{uuid4().hex}"
    with client.app.state.engine.begin() as connection:
        connection.execute(text(f"ALTER TABLE audit_logs ADD CONSTRAINT ck_t008_audit_write CHECK (request_id <> '{rid}')"))
    try:
        response = client.post(RULES, headers={**headers["analyst"], "X-Request-ID": rid}, json={
            "name": name, "rule_type": "score_threshold", "config": {"threshold": 0.5}, "scope": "all",
        })
        assert response.status_code == 500, response.text
        with client.app.state.session_factory() as session:
            assert session.scalar(select(AlertRule.id).where(AlertRule.name == name)) is None
        assert t008_events(client, rid) == []
    finally:
        with client.app.state.engine.begin() as connection:
            connection.execute(text("ALTER TABLE audit_logs DROP CONSTRAINT ck_t008_audit_write"))


def test_t008_alert_mutations_write_transactional_metadata(t008_stack):
    client, headers, accounts = t008_stack
    actor = accounts["analyst"][0]
    rid = f"t008-rule-{uuid4().hex}"
    auth = {**headers["analyst"], "X-Request-ID": rid}
    rule = create_rule(client, auth, "score_threshold", {"threshold": 0.5})
    assert t008_events(client, rid) == [("rule.create", "alert_rule", str(rule["id"]), {"rule_type": "score_threshold"}, actor)]
    with client.app.state.session_factory.begin() as session:
        company = Company(ticker=f"T{uuid4().hex[:5]}", exchange="HOSE", name="Audit company")
        session.add(company)
        session.flush()
        alert = Alert(rule_id=rule["id"], company_id=company.id, severity="info", payload="{}")
        session.add(alert)
        session.flush()
        alert_id = alert.id
    operations = [
        ("PATCH", f"{RULES}/{rule['id']}", {"name": "Updated"}, "rule.update", "alert_rule", rule["id"]),
        ("PATCH", f"{INBOX}/{alert_id}/assign", {"assigned_to": accounts["admin"][0]}, "alert.assign", "alert", alert_id),
        ("PATCH", f"{INBOX}/{alert_id}/read", None, "alert.read", "alert", alert_id),
        ("PATCH", f"{INBOX}/{alert_id}/ack", None, "alert.ack", "alert", alert_id),
        ("DELETE", f"{RULES}/{rule['id']}", None, "rule.delete", "alert_rule", rule["id"]),
    ]
    for method, path, body, action, entity, identity in operations:
        request_id = f"t008-{uuid4().hex}"
        response = client.request(method, path, json=body, headers={**headers["analyst"], "X-Request-ID": request_id})
        assert response.status_code in (200, 204), response.text
        events = t008_events(client, request_id)
        assert len(events) == 1
        assert events[0][:3] == (action, entity, str(identity))
        assert events[0][4] == actor
        assert "Updated" not in json.dumps(events) and "features" not in json.dumps(events)


def test_t008_screening_mutations_write_audit(t008_stack):
    client, headers, accounts = t008_stack
    rid = f"t008-{uuid4().hex}"
    response = client.post("/api/v1/screening/views", headers={**headers["analyst"], "X-Request-ID": rid}, json={
        "name": "Private saved name", "filters": {"year": 2025, "exchange": "HOSE", "conditions": {}},
    })
    assert response.status_code == 201, response.text
    identity = response.json()["id"]
    assert t008_events(client, rid) == [("view.create", "screening_view", str(identity), {}, accounts["analyst"][0])]
    rid = f"t008-{uuid4().hex}"
    assert client.delete(f"/api/v1/screening/views/{identity}", headers={**headers["analyst"], "X-Request-ID": rid}).status_code == 204
    assert t008_events(client, rid) == [("view.delete", "screening_view", str(identity), {}, accounts["analyst"][0])]


def test_t008_invalid_merged_rule_configuration_is_sanitized(t008_stack):
    client, headers, _ = t008_stack
    rule = create_rule(client, headers["analyst"], "score_threshold", {"threshold": 0.5})
    response = client.patch(f"{RULES}/{rule['id']}", headers=headers["analyst"], json={"config": {"threshold": -1}})
    assert response.status_code == 422
    assert "pydantic" not in response.text.lower() and "ValidationError" not in response.text
    assert response.json()["detail"] == [{"location": ["config", "threshold"], "type": "greater_than_equal"}]


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/v1/watchlists"), ("POST", "/api/v1/watchlists"),
    ("GET", "/api/v1/watchlists/1"), ("GET", "/api/v1/watchlists/1/changes"),
    ("PATCH", "/api/v1/watchlists/1"), ("DELETE", "/api/v1/watchlists/1"),
    ("POST", "/api/v1/watchlists/1/items"), ("PATCH", "/api/v1/watchlists/1/items/1"),
    ("DELETE", "/api/v1/watchlists/1/items/1"),
    ("GET", "/api/v1/reports"), ("GET", "/api/v1/reports/1/download"),
    ("POST", "/api/v1/reports/company/AAA"), ("POST", "/api/v1/reports/watchlist/1"),
    ("POST", "/api/v1/reports/screening"),
])
def test_t008_reports_and_watchlists_audit_unauthenticated_failures(t008_stack, method, path):
    client, _, _ = t008_stack
    rid = f"t008-{uuid4().hex}"
    response = client.request(method, path, headers={"X-Request-ID": rid}, json={})
    assert response.status_code == 401, response.text
    events = t008_events(client, rid)
    assert len(events) == 1
    assert events[0][3]["status_code"] == 401


@pytest.mark.parametrize("trusted,expected", [(False, "198.51.100.8"), (True, "192.0.2.44")])
def test_t008_failed_login_records_only_safe_identity_metadata(t008_stack, trusted, expected):
    from hashlib import sha256
    client, _, accounts = t008_stack
    client.app.state.settings.trusted_proxies = ["198.51.100.8"] if trusted else []
    email = accounts["analyst"][1]
    rid = f"t008-login-{uuid4().hex}"
    response = client.post("/api/v1/auth/login", json={"email": f" {email.upper()} ", "password": "private-wrong-password"},
                           headers={"X-Request-ID": rid, "X-Forwarded-For": "192.0.2.44"})
    assert response.status_code == 401, response.text
    events = t008_events(client, rid)
    assert len(events) == 1
    payload = events[0][3]
    assert payload["client_ip"] == expected
    assert payload["email_sha256_prefix"] == sha256(email.encode()).hexdigest()[:12]
    assert email not in json.dumps(payload).lower() and "password" not in json.dumps(payload).lower()


@pytest.mark.parametrize("malformed", [False, True])
def test_t008_invalid_login_records_ip_and_only_available_email_hash(t008_stack, malformed):
    from hashlib import sha256
    client, _, accounts = t008_stack
    client.app.state.settings.trusted_proxies = ["198.51.100.8"]
    email = accounts["analyst"][1]
    rid = f"t008-invalid-{uuid4().hex}"
    headers = {"X-Request-ID": rid, "X-Forwarded-For": "192.0.2.65", "Content-Type": "application/json"}
    if malformed:
        response = client.post("/api/v1/auth/login", headers=headers, content='{"email": "private-invalid-json"')
    else:
        response = client.post("/api/v1/auth/login", headers=headers, json={"email": f" {email.upper()} ", "password": ""})
    assert response.status_code == 422, response.text
    events = t008_events(client, rid)
    assert len(events) == 1
    payload = events[0][3]
    assert payload["client_ip"] == "192.0.2.65"
    if malformed:
        assert "email_sha256_prefix" not in payload
    else:
        assert payload["email_sha256_prefix"] == sha256(email.encode()).hexdigest()[:12]
    serialized = json.dumps(payload).lower()
    assert email not in serialized and "private-invalid-json" not in serialized and "password" not in serialized
    assert "pydantic" not in response.text.lower() and "private-invalid-json" not in response.text


def test_t008_untrusted_malformed_prefix_does_not_merge_trusted_client_quotas(t008_stack):
    client, _, _ = t008_stack
    client.app.state.settings.trusted_proxies = ["198.51.100.8"]
    for index in range(11):
        response = client.post("/api/v1/auth/login", json={
            "email": f"{uuid4().hex}@missing.test", "password": "wrong-password",
        }, headers={"X-Forwarded-For": f"bad, 192.0.2.{index+1}"})
        assert response.status_code == 401, response.text


def test_t008_invalid_unicode_login_keeps_clean_422_and_ip_without_email_hash(t008_stack):
    client, _, _ = t008_stack
    rid = f"t008-unicode-{uuid4().hex}"
    response = client.post("/api/v1/auth/login", headers={"Content-Type": "application/json", "X-Request-ID": rid},
                           content=json.dumps({"email": "\ud800", "password": ""}))
    assert response.status_code == 422, response.text
    events = t008_events(client, rid)
    assert len(events) == 1
    assert events[0][3]["client_ip"] == "198.51.100.8"
    assert "email_sha256_prefix" not in events[0][3]
    assert "UnicodeEncodeError" not in response.text and "pydantic" not in response.text.lower()


@pytest.mark.parametrize("trusted", [False, True])
def test_t008_login_ip_budget_uses_same_trusted_proxy_resolver(t008_stack, trusted):
    client, _, _ = t008_stack
    client.app.state.settings.trusted_proxies = ["198.51.100.8"] if trusted else []
    # Fixture logins used three requests on the immediate peer. Trusted forwarding
    # starts distinct buckets; untrusted forwarding must stay in the peer bucket.
    for index in range(11):
        response = client.post("/api/v1/auth/login", json={
            "email": f"{uuid4().hex}@missing.test", "password": "wrong-password",
        }, headers={"X-Forwarded-For": f"192.0.2.{index+1}"})
        assert response.status_code == (401 if trusted or index < 7 else 429), response.text
    if not trusted:
        assert 1 <= int(response.headers["Retry-After"]) <= 60


@pytest.mark.parametrize("method,path,body", [
    ("GET", "/users", None), ("POST", "/users", {}),
    ("PATCH", "/users/1", {}), ("DELETE", "/users/1", None),
    ("POST", "/users/1/reactivate", None), ("GET", "/audit-logs", None),
    ("GET", "/model-versions", None), ("POST", "/model-versions/1/promote", None),
    ("POST", "/model-versions/1/rollback", None), ("POST", "/jobs/batch-scoring", {}),
    ("GET", "/jobs/00000000-0000-0000-0000-000000000001", None),
])
def test_t008_every_admin_route_audits_forbidden_access(t008_stack, method, path, body):
    client, headers, accounts = t008_stack
    rid = f"t008-admin-{uuid4().hex}"
    response = client.request(method, f"/api/v1/admin{path}", headers={**headers["analyst"], "X-Request-ID": rid}, json=body)
    assert response.status_code == 403, response.text
    events = t008_events(client, rid)
    assert len(events) == 1
    assert events[0][3]["status_code"] == 403
    assert events[0][4] == accounts["analyst"][0]


def test_t008_audit_read_and_write_failures_are_logged_with_exception(t008_stack, capsys):
    from sqlalchemy import text
    client, headers, _ = t008_stack
    # Install the real JSON logging handler in the call capture context rather
    # than retaining a stream from the fixture setup capture context.
    from app.core.logging import configure_logging
    configure_logging("INFO")
    capsys.readouterr()
    with client.app.state.engine.begin() as connection:
        connection.execute(text("EXEC sp_rename 'audit_logs', 'audit_logs_t008_unavailable'"))
    try:
        response = client.get("/api/v1/admin/audit-logs", headers=headers["admin"])
        assert response.status_code == 500
        records = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")]
        for message in ("audit_log_read_failed", "audit_log_write_failed"):
            matching = [record for record in records if record.get("message", "").startswith(message)]
            assert matching, (message, records)
            assert all(record["level"] == "ERROR" and record.get("exception") for record in matching)
    finally:
        with client.app.state.engine.begin() as connection:
            connection.execute(text("EXEC sp_rename 'audit_logs_t008_unavailable', 'audit_logs'"))


@pytest.mark.parametrize("trusted,expected", [([], "127.0.0.1"), (["127.0.0.1"], "192.0.2.80")])
def test_t008_uvicorn_preserves_peer_until_application_proxy_policy(tmp_path, trusted, expected):
    import socket
    import subprocess
    import sys
    import time
    from urllib.request import Request, urlopen
    dockerfile = (Path(__file__).resolve().parents[2] / "Dockerfile").read_text(encoding="utf-8")
    assert '"--no-proxy-headers"' in dockerfile
    module = tmp_path / "t008_ip_probe.py"
    module.write_text(
        'from fastapi import FastAPI, Request\n'
        'from app.core.config import Settings\n'
        'from app.core.client_ip import client_ip\n'
        'settings = Settings(_env_file=None)\n'
        'app = FastAPI()\n'
        '@app.get("/")\n'
        'def identity(request: Request):\n'
        '    return {"ip": client_ip(request, settings.trusted_proxies)}\n', encoding="utf-8",
    )
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    environment = {**os.environ, "TRUSTED_PROXIES": json.dumps(trusted)}
    process = subprocess.Popen([
        sys.executable, "-m", "uvicorn", "t008_ip_probe:app", "--app-dir", str(tmp_path),
        "--host", "127.0.0.1", "--port", str(port), "--no-proxy-headers", "--no-access-log",
    ], env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                with urlopen(Request(f"http://127.0.0.1:{port}/", headers={"X-Forwarded-For": "192.0.2.80"}), timeout=1) as response:
                    assert json.load(response) == {"ip": expected}
                break
            except OSError:
                assert process.poll() is None, process.communicate()[1].decode()
                if time.monotonic() >= deadline:
                    pytest.fail("Real Uvicorn process did not start")
                time.sleep(0.05)
    finally:
        process.terminate()
        process.communicate(timeout=10)


INBOX = "/api/v1/alerts"
RULES = f"{INBOX}/rules"


@pytest.fixture
def alerts_app(t008_stack):
    client, authenticated, accounts = t008_stack
    sessions = client.app.state.session_factory
    with sessions.begin() as session:
        users = {name: session.get(User, accounts[role][0]) for name, role in
                 (("owner", "analyst"), ("colleague", "admin"), ("viewer", "viewer"))}
        companies = {ticker: Company(ticker=ticker, exchange="HOSE", name=ticker) for ticker in ("AAA", "BBB", "CCC")}
        session.add_all(companies.values())
        session.flush()
        watchlist = Watchlist(name="Audit watchlist", owner_id=users["owner"].id)
        session.add(watchlist)
        session.flush()
        session.add_all([WatchlistItem(watchlist_id=watchlist.id, company_id=companies[ticker].id, status="new")
                         for ticker in ("AAA", "BBB")])
    headers = {name: authenticated[role] for name, role in
               (("owner", "analyst"), ("colleague", "admin"), ("viewer", "viewer"))}
    try:
        yield client, sessions, headers, watchlist.id, companies, users
    finally:
        company_ids = [company.id for company in companies.values()]
        with sessions.begin() as session:
            for model in (Alert, Score, WatchlistItem):
                session.execute(delete(model).where(model.company_id.in_(company_ids)))
            session.execute(delete(Company).where(Company.id.in_(company_ids)))


def add_score(session, company, year, value, model="v1"):
    session.add(Score(company_id=company.id, fiscal_year=year, score=value,
                      threshold=0.5, prediction=value >= 0.5, model_version=model))


def create_rule(client, headers, rule_type, config, scope="all"):
    response = client.post(RULES, headers=headers, json={
        "name": rule_type, "rule_type": rule_type, "config": config, "scope": scope,
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_alert_evaluator_helper_delivers_inbox_and_retry_is_idempotent(alerts_app):
    client, sessions, headers, watchlist, companies, users = alerts_app
    owner = headers["owner"]
    rule = create_rule(client, owner, "score_threshold", {"threshold": 0.5, "severity": "critical"},
                       {"watchlist_id": watchlist})
    with sessions.begin() as session:
        add_score(session, companies["AAA"], 2024, 0.6)
        add_score(session, companies["AAA"], 2025, 0.7)
        add_score(session, companies["BBB"], 2025, 0.5)
        add_score(session, companies["CCC"], 2025, 0.8)

    from app.modules.alerts.evaluator import evaluate_alert_rules

    batch_id = str(uuid4())
    with sessions.begin() as session:
        assert evaluate_alert_rules(session, batch_id, 2025, "v1") == 1
    with sessions.begin() as session:
        assert evaluate_alert_rules(session, batch_id, 2025, "v1") == 0
    query = {"unresolved": True, "is_read": False, "severity": "critical", "company_id": companies["AAA"].id}
    inbox = client.get(INBOX, headers=owner, params=query).json()
    assert inbox["total"] == 1
    alert = inbox["items"][0]
    assert (alert["rule_id"], alert["ticker"], alert["payload"]["score"]) == (rule["id"], "AAA", 0.7)
    path = f"{INBOX}/{alert['id']}"
    assert client.patch(f"{path}/ack", headers=headers["colleague"]).status_code == 404
    assert client.patch(f"{path}/read", headers=owner).json()["is_read"] is True
    first_ack = client.patch(f"{path}/ack", headers=owner).json()
    assert first_ack["acknowledged_by"] == users["owner"].id
    assert client.patch(f"{path}/ack", headers=owner).json()["acknowledged_at"] == first_ack["acknowledged_at"]
    assert client.get(INBOX, headers=owner, params={"unresolved": True}).json()["total"] == 0

    inactive = client.patch(f"{RULES}/{rule['id']}", headers=owner, json={"is_active": False}).json()
    assert inactive["is_active"] is False
    with sessions.begin() as session:
        assert evaluate_alert_rules(session, str(uuid4()), 2025, "v1") == 0
    with sessions() as session:
        assert len(session.scalars(select(Alert).where(Alert.rule_id == rule["id"])).all()) == 1


def test_rule_validation_and_owner_boundaries(alerts_app):
    client, _, headers, watchlist, _, _ = alerts_app
    owner, colleague = headers["owner"], headers["colleague"]
    scope = {"watchlist_id": watchlist}
    create_body = {"name": "Cảnh báo", "rule_type": "score_threshold", "config": {"threshold": 0.5}, "scope": scope}
    assert client.post(RULES, headers=colleague, json=create_body).status_code == 404
    assert client.post(RULES, headers=headers["viewer"], json=create_body).status_code == 404
    assert client.post(RULES, headers=owner, json={**create_body, "config": {"threshold": True}}).status_code == 422
    invalid_missing = {**create_body, "rule_type": "missing_data", "config": {}, "scope": "all"}
    assert client.post(RULES, headers=owner, json=invalid_missing).status_code == 422
    rule = create_rule(client, owner, "score_threshold", {"threshold": 0.5, "severity": "warning"}, scope)
    path = f"{RULES}/{rule['id']}"
    assert client.get(RULES, headers=colleague).json() == []
    assert client.patch(path, headers=colleague, json={"is_active": False}).status_code == 404
    assert client.patch(path, headers=owner, json={"config": {"threshold": -1}}).status_code == 422
    updated = client.patch(path, headers=owner, json={"config": {"threshold": 0.7}})
    assert updated.status_code == 200
    assert updated.json()["config"] == {"threshold": 0.7, "severity": "warning"}
    assert client.delete(path, headers=owner).status_code == 204
    assert client.get(RULES, headers=owner).json() == []


def test_batch_evaluates_changes_risk_transition_and_missing_watchlist_data(alerts_app):
    client, sessions, headers, watchlist, companies, _ = alerts_app
    owner = headers["owner"]
    scope = {"watchlist_id": watchlist}
    absolute = create_rule(client, owner, "score_change", {"threshold": 0.1})
    increase = create_rule(client, owner, "score_change", {"threshold": 0.1, "direction": "increase"})
    risk = create_rule(client, owner, "risk_level_change", {"severity": "warning"})
    missing = create_rule(client, owner, "missing_data", {}, scope)
    with sessions.begin() as session:
        add_score(session, companies["AAA"], 2024, 0.2)
        add_score(session, companies["AAA"], 2025, 0.7)
        add_score(session, companies["BBB"], 2025, 0.8, model="other")
        add_score(session, companies["CCC"], 2024, 0.9)
        add_score(session, companies["CCC"], 2025, 0.6)

    from app.modules.alerts.evaluator import evaluate_alert_rules

    with sessions.begin() as session:
        assert evaluate_alert_rules(session, str(uuid4()), 2025, "v1") == 5
    alerts = client.get(INBOX, headers=owner).json()["items"]
    assert {(alert["rule_id"], alert["ticker"]) for alert in alerts} == {
        (absolute["id"], "AAA"), (absolute["id"], "CCC"), (increase["id"], "AAA"),
        (risk["id"], "AAA"), (missing["id"], "BBB"),
    }
    assert all(alert["payload"]["fiscal_year"] == 2025 for alert in alerts)


def test_inbox_date_range_keeps_midnight_timestamp_offset(alerts_app):
    client, sessions, headers, _, companies, _ = alerts_app
    owner = headers["owner"]
    rule = create_rule(client, owner, "score_threshold", {"threshold": 0.5})
    with sessions.begin() as session:
        session.add(Alert(rule_id=rule["id"], company_id=companies["AAA"].id, severity="info", payload="{}",
                          triggered_at=datetime(2024, 12, 31, 18)))

    assert client.get(INBOX, headers=owner, params={"date_to": "2025-01-01T00:00:00+07:00"}).json()["total"] == 0
    assert client.get(INBOX, headers=owner, params={"date_to": "2024-12-31"}).json()["total"] == 1
    reversed_dates = {"date_from": "2025-01-01T00:00:00Z", "date_to": "2024-12-31"}
    assert client.get(INBOX, headers=owner, params=reversed_dates).status_code == 422


def test_assigned_alert_is_actionable_and_survives_rule_deletion(alerts_app):
    client, sessions, headers, _, companies, users = alerts_app
    owner, colleague = headers["owner"], headers["colleague"]
    rule = create_rule(client, owner, "score_threshold", {"threshold": 0.5})
    with sessions.begin() as session:
        session.add_all([Alert(rule_id=rule["id"], company_id=companies[ticker].id, severity="info", payload="{}")
                         for ticker in ("AAA", "BBB")])

    first_page = client.get(INBOX, headers=owner, params={"page_size": 1}).json()
    second_page = client.get(INBOX, headers=owner, params={"page_size": 1, "page": 2}).json()
    alert = first_page["items"][0]
    assert first_page["total"] == 2 and alert["id"] != second_page["items"][0]["id"]
    triggered_date = date.fromisoformat(alert["triggered_at"][:10])
    assert client.get(INBOX, headers=owner, params={"date_to": triggered_date}).json()["total"] == 2
    assert client.get(INBOX, headers=owner, params={"date_to": triggered_date - timedelta(days=1)}).json()["total"] == 0

    path = f"{INBOX}/{alert['id']}"
    assert client.get(INBOX, headers=colleague).json()["total"] == 0
    assert client.patch(f"{path}/assign", headers=owner, json={"assigned_to": users["colleague"].id}).status_code == 200
    assert client.delete(f"{RULES}/{rule['id']}", headers=owner).status_code == 204
    assert client.get(INBOX, headers=colleague).json()["total"] == 1
    ack = client.patch(f"{path}/ack", headers=colleague)
    assert ack.status_code == 200
    assert ack.json()["acknowledged_by"] == users["colleague"].id
    assert ack.json()["is_read"] is True
    assert client.get(INBOX, headers=owner, params={"unresolved": True}).json()["total"] == 1


def test_risk_level_change_triggers_medium_to_high_and_deduplicates_across_batches(alerts_app):
    client, sessions, headers, watchlist, companies, _ = alerts_app
    owner = headers["owner"]
    risk = create_rule(client, owner, "risk_level_change", {"severity": "warning"})
    threshold = create_rule(client, owner, "score_threshold", {"threshold": 0.5})
    with sessions.begin() as session:
        add_score(session, companies["AAA"], 2024, 0.30)  # medium (0.25..0.5)
        add_score(session, companies["AAA"], 2025, 0.70)  # high (>= 0.5)
        session.add(Score(
            company_id=companies["BBB"].id, fiscal_year=2025, score=0.95,
            threshold=0.5, prediction=True, model_version="v1", run_purpose="shadow",
        ))

    from app.modules.alerts.evaluator import evaluate_alert_rules

    with sessions.begin() as session:
        assert evaluate_alert_rules(session, str(uuid4()), 2025, "v1") == 2
    items = client.get(INBOX, headers=owner).json()["items"]
    assert {(item["rule_id"], item["ticker"]) for item in items} == {
        (risk["id"], "AAA"), (threshold["id"], "AAA"),
    }

    # Re-evaluating with a NEW batch_id on unchanged scores must create 0 duplicate alerts.
    with sessions.begin() as session:
        assert evaluate_alert_rules(session, str(uuid4()), 2025, "v1") == 0

    # Changing the score updates the fingerprint and creates a fresh alert.
    with sessions.begin() as session:
        row = session.scalar(select(Score).where(
            Score.company_id == companies["AAA"].id, Score.fiscal_year == 2025,
        ))
        row.score = 0.85
    with sessions.begin() as session:
        assert evaluate_alert_rules(session, str(uuid4()), 2025, "v1") == 2


def test_acknowledge_marks_read_and_watchlist_delete_disables_linked_rules(alerts_app):
    client, sessions, headers, watchlist, companies, _ = alerts_app
    owner = headers["owner"]
    scoped = create_rule(client, owner, "score_threshold", {"threshold": 0.5}, {"watchlist_id": watchlist})
    global_rule = create_rule(client, owner, "score_threshold", {"threshold": 0.5}, "all")
    with sessions.begin() as session:
        alert = Alert(rule_id=scoped["id"], company_id=companies["AAA"].id, severity="info", payload="{}")
        session.add(alert)
        session.flush()
        alert_id = alert.id

    ack = client.patch(f"{INBOX}/{alert_id}/ack", headers=owner)
    assert ack.status_code == 200
    assert ack.json()["is_read"] is True
    assert client.get(INBOX, headers=owner, params={"is_read": False}).json()["total"] == 0

    assert client.delete(f"/api/v1/watchlists/{watchlist}", headers=owner).status_code == 204
    rules = {row["id"]: row for row in client.get(RULES, headers=owner).json()}
    assert rules[scoped["id"]]["is_active"] is False
    assert rules[global_rule["id"]]["is_active"] is True


def test_inbox_exposes_can_assign_by_rule_ownership_and_role(alerts_app):
    client, sessions, headers, watchlist, companies, users = alerts_app
    owner, viewer = headers["owner"], headers["viewer"]
    rule = create_rule(client, owner, "score_threshold", {"threshold": 0.5}, {"watchlist_id": watchlist})
    with sessions.begin() as session:
        session.add(Alert(
            rule_id=rule["id"], company_id=companies["AAA"].id, severity="warning",
            assigned_to=users["viewer"].id, payload="{}",
        ))
    owner_item = client.get(INBOX, headers=owner).json()["items"][0]
    viewer_item = client.get(INBOX, headers=viewer).json()["items"][0]
    assert owner_item["can_assign"] is True
    assert viewer_item["can_assign"] is False


def test_evaluator_keeps_rules_owned_by_legacy_member(alerts_app):
    client, sessions, headers, watchlist, companies, users = alerts_app
    owner = headers["owner"]
    create_rule(client, owner, "score_threshold", {"threshold": 0.5}, {"watchlist_id": watchlist})
    with sessions.begin() as session:
        add_score(session, companies["AAA"], 2025, 0.8)
        user = session.get(User, users["owner"].id)
        user.role = "viewer"

    from app.modules.alerts.evaluator import evaluate_alert_rules

    with sessions.begin() as session:
        assert evaluate_alert_rules(session, str(uuid4()), 2025, "v1") == 1


def test_rule_response_exposes_watchlist_metadata_and_blocks_reenabling_deleted_watchlist_rule(alerts_app):
    client, _, headers, watchlist, _, _ = alerts_app
    owner = headers["owner"]
    scoped = create_rule(client, owner, "score_threshold", {"threshold": 0.5}, {"watchlist_id": watchlist})
    global_rule = create_rule(client, owner, "score_threshold", {"threshold": 0.5}, "all")
    assert scoped["watchlist_deleted"] is False
    assert scoped["watchlist_name"] == "Audit watchlist"
    assert global_rule["watchlist_deleted"] is False
    assert global_rule["watchlist_name"] is None

    assert client.delete(f"/api/v1/watchlists/{watchlist}", headers=owner).status_code == 204
    rules = {row["id"]: row for row in client.get(RULES, headers=owner).json()}
    assert rules[scoped["id"]]["is_active"] is False
    assert rules[scoped["id"]]["watchlist_deleted"] is True
    assert rules[scoped["id"]]["watchlist_name"] == "Audit watchlist"
    assert rules[global_rule["id"]]["watchlist_deleted"] is False
    assert rules[global_rule["id"]]["watchlist_name"] is None

    assert client.patch(f"{RULES}/{scoped['id']}", headers=owner, json={"is_active": True}).status_code == 409
    assert client.patch(f"{RULES}/{scoped['id']}", headers=owner, json={"name": "Still renamable"}).status_code == 200
    rebound = client.patch(
        f"{RULES}/{scoped['id']}", headers=owner, json={"scope": "all", "is_active": True},
    )
    assert rebound.status_code == 200, rebound.text
    assert rebound.json()["is_active"] is True
    assert rebound.json()["watchlist_deleted"] is False
    assert rebound.json()["watchlist_name"] is None


def test_assign_accepts_legacy_member_but_rejects_acknowledged_alerts_and_noops(alerts_app):
    client, sessions, headers, _, companies, users = alerts_app
    owner = headers["owner"]
    rule = create_rule(client, owner, "score_threshold", {"threshold": 0.5})
    with sessions.begin() as session:
        alert = Alert(rule_id=rule["id"], company_id=companies["AAA"].id, severity="info", payload="{}")
        session.add(alert)
        session.flush()
        alert_id = alert.id

    assert client.patch(
        f"{INBOX}/{alert_id}/assign", headers=owner, json={"assigned_to": users["viewer"].id},
    ).status_code == 200
    assert client.patch(
        f"{INBOX}/{alert_id}/assign", headers=owner, json={"assigned_to": users["colleague"].id},
    ).status_code == 200

    rid1 = f"read-1-{uuid4().hex}"
    rid2 = f"read-2-{uuid4().hex}"
    assert client.patch(f"{INBOX}/{alert_id}/read", headers={**owner, "X-Request-ID": rid1}).status_code == 200
    assert client.patch(f"{INBOX}/{alert_id}/read", headers={**owner, "X-Request-ID": rid2}).status_code == 200
    assert len(t008_events(client, rid1)) == 1
    assert t008_events(client, rid2) == []

    rid3 = f"ack-1-{uuid4().hex}"
    rid4 = f"ack-2-{uuid4().hex}"
    assert client.patch(f"{INBOX}/{alert_id}/ack", headers={**owner, "X-Request-ID": rid3}).status_code == 200
    assert client.patch(f"{INBOX}/{alert_id}/ack", headers={**owner, "X-Request-ID": rid4}).status_code == 200
    assert len(t008_events(client, rid3)) == 1
    assert t008_events(client, rid4) == []

    rid_fail = f"assign-ack-{uuid4().hex}"
    assert client.patch(
        f"{INBOX}/{alert_id}/assign",
        headers={**owner, "X-Request-ID": rid_fail},
        json={"assigned_to": None},
    ).status_code == 409
    events = t008_events(client, rid_fail)
    assert len(events) == 1
    assert events[0][1] == "endpoint"
    assert events[0][3]["status_code"] == 409


def test_alerts_router_audits_failures_only(alerts_app):
    client, _, headers, _, _, _ = alerts_app
    ok_rid = f"alerts-ok-{uuid4().hex}"
    assert client.get(RULES, headers={**headers["owner"], "X-Request-ID": ok_rid}).status_code == 200
    assert client.get(f"{INBOX}/summary", headers={**headers["owner"], "X-Request-ID": ok_rid}).status_code == 200
    assert client.get(INBOX, headers={**headers["owner"], "X-Request-ID": ok_rid}).status_code == 200
    assert t008_events(client, ok_rid) == []

    fail_rid = f"alerts-403-{uuid4().hex}"
    assert client.post(
        RULES,
        headers={**headers["viewer"], "X-Request-ID": fail_rid},
        json={"name": "Nope", "rule_type": "score_threshold", "config": {"threshold": 0.5}, "scope": {"watchlist_id": 2147483647}},
    ).status_code == 404
    events = t008_events(client, fail_rid)
    assert len(events) == 1
    assert events[0][1] == "endpoint"
    assert events[0][3]["status_code"] == 404
