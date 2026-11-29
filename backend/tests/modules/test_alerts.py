from datetime import date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.mssql import BIT, DATETIME2
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.security import create_access_token
from app.db.base import Base, _json_is_valid, utc_timestamp
from app.main import create_app
from app.modules.alerts.models import Alert, AlertRule
from app.modules.companies.models import Company
from app.modules.scores.models import Score
from app.modules.users.models import User
from app.modules.watchlist.models import Watchlist, WatchlistItem


INBOX = "/api/v1/alerts"
RULES = f"{INBOX}/rules"


@compiles(utc_timestamp, "sqlite")
def sqlite_timestamp(element, compiler, **kwargs):
    return "CURRENT_TIMESTAMP"


@compiles(_json_is_valid, "sqlite")
def sqlite_json_is_valid(element, compiler, **kwargs):
    return f"json_valid({compiler.process(element.clauses, **kwargs)})"


@compiles(BIT, "sqlite")
def sqlite_bit(element, compiler, **kwargs):
    return "BOOLEAN"


@compiles(DATETIME2, "sqlite")
def sqlite_datetime2(element, compiler, **kwargs):
    return "DATETIME"


@pytest.fixture
def sqlite_engine(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'alerts.sqlite').as_posix()}")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(params=["sqlite_engine", "database"])
def alerts_app(request):
    engine = request.getfixturevalue(request.param)
    tables = [model.__table__ for model in (User, Company, Score, Watchlist, WatchlistItem, AlertRule, Alert)]
    Base.metadata.create_all(engine, tables=tables)
    settings = Settings(env="test", jwt_secret="alert-test-signing-key")
    app = create_app(settings)
    sessions = sessionmaker(engine, expire_on_commit=False)
    app.state.session_factory = sessions
    try:
        with sessions.begin() as session:
            users = {name: User(email=f"{name}@example.test", role=role, full_name=name, hashed_password="unused")
                     for name, role in [("owner", "analyst"), ("colleague", "analyst"), ("viewer", "viewer")]}
            companies = {ticker: Company(ticker=ticker, exchange="HOSE", name=ticker) for ticker in ("AAA", "BBB", "CCC")}
            session.add_all([*users.values(), *companies.values()])
            session.flush()
            watchlist = Watchlist(name="Khách hàng vay", owner_id=users["owner"].id)
            session.add(watchlist)
            session.flush()
            session.add_all([WatchlistItem(watchlist_id=watchlist.id, company_id=companies[ticker].id, status="new")
                             for ticker in ("AAA", "BBB")])
        headers = {name: {"Authorization": f"Bearer {create_access_token(str(user.id), settings)}"}
                   for name, user in users.items()}
        # Use a real API client and session without loading a model for unrelated inference endpoints.
        yield TestClient(app), sessions, headers, watchlist.id, companies, users
    finally:
        Base.metadata.drop_all(engine, tables=tables)


def add_score(session, company, year, value, model="v1"):
    session.add(Score(company_id=company.id, fiscal_year=year, score=value,
                      threshold=0.5, prediction=value >= 0.5, model_version=model))


def create_rule(client, headers, rule_type, config, scope="all"):
    response = client.post(RULES, headers=headers, json={
        "name": rule_type, "rule_type": rule_type, "config": config, "scope": scope,
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_threshold_batch_delivers_inbox_alert_and_retry_is_idempotent(alerts_app, monkeypatch):
    client, sessions, headers, watchlist, companies, users = alerts_app
    owner = headers["owner"]
    rule = create_rule(client, owner, "score_threshold", {"threshold": 0.5, "severity": "critical"},
                       {"watchlist_id": watchlist})
    with sessions.begin() as session:
        add_score(session, companies["AAA"], 2024, 0.6)
        add_score(session, companies["AAA"], 2025, 0.7)
        add_score(session, companies["BBB"], 2025, 0.5)
        add_score(session, companies["CCC"], 2025, 0.8)

    from app.workers.celery_app import celery_app

    monkeypatch.setattr("app.workers.alerts.create_database_engine", lambda *_args, **_kwargs: sessions.kw["bind"])
    task = celery_app.tasks["alerts.evaluate_batch"]
    args = [str(uuid4()), 2025, "v1"]
    assert task.apply(args=args, throw=True).get() == 1
    assert task.apply(args=args, throw=True).get() == 0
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
    assert task.apply(args=[str(uuid4()), 2025, "v1"], throw=True).get() == 0
    with sessions() as session:
        assert len(session.scalars(select(Alert)).all()) == 1


def test_rule_validation_and_owner_boundaries(alerts_app):
    client, _, headers, watchlist, _, _ = alerts_app
    owner, colleague = headers["owner"], headers["colleague"]
    scope = {"watchlist_id": watchlist}
    create_body = {"name": "Cảnh báo", "rule_type": "score_threshold", "config": {"threshold": 0.5}, "scope": scope}
    assert client.post(RULES, headers=colleague, json=create_body).status_code == 404
    assert client.post(RULES, headers=headers["viewer"], json=create_body).status_code == 403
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
    assert client.get(INBOX, headers=owner, params={"unresolved": True}).json()["total"] == 1
