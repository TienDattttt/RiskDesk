import json
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password
from app.db.base import Base
from app.main import create_app
from app.modules.alerts.models import Alert, AlertRule
from app.modules.audit.models import AuditLog
from app.modules.companies.models import Company
from app.modules.scores.models import Score
from app.modules.users.models import User
from app.modules.watchlist.models import Watchlist, WatchlistItem, WatchlistView


WATCHLISTS = "/api/v1/watchlists"


@pytest.fixture
def working_list(seeded_settings, database, login):
    tables = [model.__table__ for model in (Watchlist, WatchlistItem, WatchlistView, AlertRule, Alert)]
    Base.metadata.create_all(database, tables=tables)
    try:
        with TestClient(create_app(seeded_settings)) as client:
            with client.app.state.session_factory.begin() as session:
                session.add(User(
                    email="second@example.test", full_name="Second analyst", role="analyst",
                    hashed_password=hash_password("second-analyst-password"),
                ))
                companies = [Company(ticker=ticker, name=ticker, exchange="HOSE") for ticker in ("AAA", "BBB", "CCC")]
                session.add_all(companies)
                session.flush()
                company_ids = {company.ticker: company.id for company in companies}
            users = {role: login(client, role) for role in ("admin", "analyst", "viewer")}
            response = client.post("/api/v1/auth/login", json={
                "email": "second@example.test", "password": "second-analyst-password",
            })
            assert response.status_code == 200, response.text
            users["second"] = response.json()
            headers = {role: {"Authorization": f"Bearer {user['access_token']}"} for role, user in users.items()}
            yield client, headers, {role: user["user_info"]["id"] for role, user in users.items()}, company_ids
    finally:
        Base.metadata.drop_all(database, tables=tables)


def create_watchlist(client, headers):
    response = client.post(WATCHLISTS, headers=headers, json={
        "name": "Khách hàng vay Q4/2026", "description": "Danh sách theo dõi",
    })
    assert response.status_code == 201, response.text
    return f"{WATCHLISTS}/{response.json()['id']}"


def add_item(client, path, headers, ticker, **fields):
    response = client.post(f"{path}/items", headers=headers, json={"ticker": ticker, **fields})
    assert response.status_code == 201, response.text
    return response.json()


def score(company_id, at, value, version="v1", year=2025, threshold=0.5):
    return Score(
        company_id=company_id, fiscal_year=year, scored_at=at, score=value,
        prediction=value >= threshold, threshold=threshold, model_version=version,
    )


def test_analyst_manages_three_companies_and_every_mutation_is_audited(working_list):
    client, headers, users, companies = working_list
    analyst = {**headers["analyst"], "X-Request-ID": f"watchlist-{uuid4().hex}"}
    path = create_watchlist(client, analyst)
    for ticker in companies:
        item = add_item(client, path, analyst, ticker.lower(), note="đã gọi hỏi thăm", assigned_to=users["second"])
        assert item["status"] == "new"
        assert item["company_id"] == companies[ticker]
    with client.app.state.session_factory.begin() as session:
        session.add(score(companies["AAA"], datetime(2025, 6, 1), 0.75))
    detail = client.get(path, headers=analyst).json()
    assert detail["previous_viewed_at"] is None
    assert len(detail["items"]) == 3
    assert detail["items"][0]["latest_score"]["score"] == 0.75
    assert detail["items"][0]["latest_score"]["risk_level"] == "high"
    assert detail["items"][1]["latest_score"] is None

    item_path = f"{path}/items/{companies['AAA']}"
    response = client.patch(item_path, headers=analyst, json={
        "note": "đang xem xét gia hạn", "assigned_to": None, "status": "under_review",
    })
    assert response.status_code == 200, response.text
    assert response.json()["note"] == "đang xem xét gia hạn"
    assert response.json()["assigned_to"] is None
    assert response.json()["status"] == "under_review"
    assert client.delete(item_path, headers=analyst).status_code == 204
    assert client.delete(item_path, headers=analyst).status_code == 404
    response = client.patch(path, headers=analyst, json={"name": "Khách hàng Q4", "description": None})
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Khách hàng Q4"
    assert response.json()["description"] is None
    assert client.delete(path, headers=analyst).status_code == 204
    assert client.get(path, headers=analyst).status_code == 404
    assert client.get(WATCHLISTS, headers=headers["admin"]).json() == []

    with client.app.state.session_factory() as session:
        logs = session.scalars(select(AuditLog).where(
            AuditLog.request_id == analyst["X-Request-ID"],
        ).order_by(AuditLog.id)).all()
        assert [(log.action, log.entity_type) for log in logs] == [
            ("watchlist.create", "watchlist"),
            *[("watchlist_item.create", "watchlist_item")] * 3,
            ("watchlist_item.update", "watchlist_item"),
            ("watchlist_item.delete", "watchlist_item"),
            ("watchlist.update", "watchlist"),
            ("watchlist.delete", "watchlist"),
        ]
        assert all(log.user_id == users["analyst"] and log.entity_id for log in logs)
        assert json.loads(logs[4].payload)["before"]["note"] == "đã gọi hỏi thăm"
        assert json.loads(logs[4].payload)["after"]["note"] == "đang xem xét gia hạn"
        assert len(session.scalars(select(WatchlistItem)).all()) == 2


def test_watchlist_ownership_covers_collection_detail_changes_and_mutations(working_list):
    client, headers, _, companies = working_list
    path = create_watchlist(client, headers["analyst"])
    add_item(client, path, headers["analyst"], "AAA")
    item_path = f"{path}/items/{companies['AAA']}"
    assert client.get(WATCHLISTS).status_code == 401
    assert client.get(WATCHLISTS, headers=headers["second"]).json() == []
    assert client.get(WATCHLISTS, headers=headers["viewer"]).json() == []
    assert len(client.get(WATCHLISTS, headers=headers["admin"]).json()) == 1
    assert client.get(path, headers=headers["admin"]).status_code == 200
    for role in ("second", "viewer"):
        for url in (path, f"{path}/changes"):
            assert client.get(url, headers=headers[role]).status_code == 404
    for method, url, payload in [
        ("PATCH", path, {"name": "Changed"}),
        ("DELETE", path, None),
        ("POST", f"{path}/items", {"ticker": "BBB"}),
        ("PATCH", item_path, {"note": "Unauthorized"}),
        ("DELETE", item_path, None),
    ]:
        for role, status_code in (("second", 404), ("viewer", 403), ("admin", 404)):
            assert client.request(method, url, headers=headers[role], json=payload).status_code == status_code
    assert client.post(WATCHLISTS, headers=headers["viewer"], json={"name": "Viewer list"}).status_code == 403


def test_item_validation_and_duplicate_insert_preserve_existing_item(working_list):
    client, headers, _, companies = working_list
    analyst = headers["analyst"]
    assert client.post(WATCHLISTS, headers=analyst, json={"name": "  "}).status_code == 422
    path = create_watchlist(client, analyst)
    add_item(client, path, analyst, "AAA", note="original")
    item_path = f"{path}/items/{companies['AAA']}"
    for fields, status_code in [
        ({"ticker": " AAA ", "note": "overwrite"}, 409),
        ({"ticker": "MISSING"}, 404),
        ({"ticker": "BBB", "assigned_to": 99999}, 422),
        ({"ticker": "BBB", "status": "closed"}, 422),
    ]:
        assert client.post(f"{path}/items", headers=analyst, json=fields).status_code == status_code
    for fields in ({}, {"status": None}, {"status": "closed"}):
        assert client.patch(item_path, headers=analyst, json=fields).status_code == 422
    assert client.patch(path, headers=analyst, json={"name": None}).status_code == 422
    items = client.get(path, headers=analyst).json()["items"]
    assert [(item["ticker"], item["note"]) for item in items] == [("AAA", "original")]


def test_name_validation_uses_sql_server_unicode_capacity(working_list):
    client, headers, _, _ = working_list
    analyst = headers["analyst"]
    longest_name = "\U0001f4cb" * 127 + "x"
    response = client.post(WATCHLISTS, headers=analyst, json={"name": longest_name})
    assert response.status_code == 201, response.text
    assert response.json()["name"] == longest_name
    path = f"{WATCHLISTS}/{response.json()['id']}"
    too_long = {"name": "\U0001f4cb" * 128}
    assert client.post(WATCHLISTS, headers=analyst, json=too_long).status_code == 422
    assert client.patch(path, headers=analyst, json=too_long).status_code == 422


def test_changes_compares_latest_score_and_risk_to_iso_cutoff(working_list):
    client, headers, _, companies = working_list
    analyst = headers["analyst"]
    path = create_watchlist(client, analyst)
    for ticker in companies:
        add_item(client, path, analyst, ticker)
    before, after = datetime(2025, 12, 31, 17), datetime(2025, 12, 31, 17, 30)
    with client.app.state.session_factory.begin() as session:
        session.add_all([
            score(companies["AAA"], before, 0.25),
            score(companies["AAA"], after, 0.75, "v2"),
            score(companies["AAA"], after, 0.00, "v3", year=2024),
            score(companies["BBB"], before, 0.30),
            score(companies["BBB"], after, 0.30, "v2", threshold=0.25),
            score(companies["CCC"], before, 0.25),
            score(companies["CCC"], after, 0.25, "v2"),
        ])
    response = client.get(f"{path}/changes", headers=analyst, params={"since": "2026-01-01T00:00:00+07:00"})
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [(item["ticker"], item["score_delta"], item["risk_level_changed"]) for item in items] == [
        ("AAA", 0.5, True), ("BBB", 0.0, True),
    ]
    assert items[0]["previous_score"]["risk_level"] == "medium"
    assert items[0]["latest_score"]["risk_level"] == "high"
    assert client.get(f"{path}/changes?since=2026-01-01", headers=analyst).json()["items"] == []
    assert client.get(f"{path}/changes?since=invalid", headers=analyst).status_code == 422
    assert client.get(f"{path}/changes?since=2026-01-01x12:00:00", headers=analyst).status_code == 422


def test_detail_tracks_previous_view_per_user_and_shows_scoped_new_alerts(working_list):
    client, headers, users, companies = working_list
    analyst, admin = headers["analyst"], headers["admin"]
    path = create_watchlist(client, analyst)
    add_item(client, path, analyst, "AAA")
    add_item(client, path, analyst, "BBB")
    with client.app.state.session_factory.begin() as session:
        session.add(score(companies["AAA"], datetime(2025, 1, 1), 0.25))
        owned = AlertRule(name="Hạn mức", rule_type="threshold", config="{}", owner_id=users["analyst"])
        other = AlertRule(name="Private", rule_type="threshold", config="{}", owner_id=users["second"])
        session.add_all([owned, other])
        session.flush()
        alert_rule_id = owned.id
        session.add_all([
            Alert(rule_id=owned.id, company_id=companies["AAA"], severity="medium", payload="{}"),
            Alert(rule_id=other.id, company_id=companies["AAA"], severity="high", payload="{}"),
        ])
    first = client.get(path, headers=analyst).json()
    assert first["previous_viewed_at"] is None
    assert first["items"][0]["score_changed"] is False
    assert [alert["rule_name"] for alert in first["items"][0]["new_alerts"]] == ["Hạn mức"]
    admin_view = client.get(path, headers=admin).json()
    assert admin_view["items"][0]["new_alerts"] == []

    changed_at = datetime.fromisoformat(admin_view["viewed_at"]).replace(tzinfo=None) + timedelta(microseconds=1)
    with client.app.state.session_factory.begin() as session:
        session.add_all([
            score(companies["AAA"], changed_at, 0.75, "v2"),
            score(companies["BBB"], changed_at, 0.125, "v2"),
            Alert(rule_id=alert_rule_id, company_id=companies["AAA"], severity="high", payload='{"signal":"new"}'),
        ])
    assert [item["ticker"] for item in client.get(f"{path}/changes", headers=analyst).json()["items"]] == ["AAA", "BBB"]
    second = client.get(path, headers=analyst).json()
    assert second["previous_viewed_at"] == first["viewed_at"]
    assert second["items"][0]["score_delta"] == 0.5
    assert second["items"][0]["risk_level_changed"] is True
    assert second["items"][0]["new_alerts"][0]["payload"] == {"signal": "new"}
    assert second["items"][1]["score_changed"] is True
    assert second["items"][1]["previous_score"] is None
    assert second["items"][1]["score_delta"] is None
    third = client.get(path, headers=analyst).json()
    assert third["items"][0]["score_changed"] is False
    assert third["items"][0]["new_alerts"] == []
    assert client.get(path, headers=admin).json()["items"][0]["score_delta"] == 0.5


def test_previous_view_uses_recorded_score_even_if_original_row_is_corrected(working_list):
    client, headers, _, companies = working_list
    analyst = headers["analyst"]
    path = create_watchlist(client, analyst)
    add_item(client, path, analyst, "AAA")
    with client.app.state.session_factory.begin() as session:
        saved = score(companies["AAA"], datetime(2025, 1, 1), 0.25)
        session.add(saved)
        session.flush()
        score_id = saved.id
    first = client.get(path, headers=analyst).json()
    assert first["items"][0]["latest_score"]["score"] == 0.25
    with client.app.state.session_factory.begin() as session:
        saved = session.get(Score, score_id)
        saved.score = 0.75
        saved.prediction = True
    changes = client.get(f"{path}/changes", headers=analyst).json()
    assert [(item["ticker"], item["score_delta"]) for item in changes["items"]] == [("AAA", 0.5)]
    changes_by_date = client.get(f"{path}/changes", headers=analyst, params={"since": first["viewed_at"]}).json()
    assert changes_by_date["items"] == changes["items"]
    detail = client.get(path, headers=analyst).json()
    assert detail["items"][0]["previous_score"]["score"] == 0.25
    assert detail["items"][0]["score_delta"] == 0.5


def test_item_insert_rolls_back_if_audit_cannot_be_written(working_list):
    client, headers, _, _ = working_list
    analyst = headers["analyst"]
    path = create_watchlist(client, analyst)
    with client.app.state.engine.begin() as connection:
        connection.exec_driver_sql("""
            ALTER TABLE audit_logs ADD CONSTRAINT test_reject_item_audit
            CHECK (action <> 'watchlist_item.create')
        """)
    try:
        with pytest.raises(IntegrityError, match="test_reject_item_audit"):
            client.post(f"{path}/items", headers=analyst, json={"ticker": "AAA"})
        detail = client.get(path, headers=analyst).json()
        assert detail["items"] == []
    finally:
        with client.app.state.engine.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE audit_logs DROP CONSTRAINT test_reject_item_audit")
