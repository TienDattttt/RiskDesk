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


def score(company_id, at, value, version="test-v1", year=2025, threshold=0.5):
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
        business_logs = [log for log in logs if log.entity_type != "endpoint"]
        failure_logs = [log for log in logs if log.entity_type == "endpoint"]
        assert len(logs) == 10
        assert [(log.action, log.entity_type) for log in business_logs] == [
            ("watchlist.create", "watchlist"),
            *[("watchlist_item.create", "watchlist_item")] * 3,
            ("watchlist_item.update", "watchlist_item"),
            ("watchlist_item.delete", "watchlist_item"),
            ("watchlist.update", "watchlist"),
            ("watchlist.delete", "watchlist"),
        ]
        assert all(log.user_id == users["analyst"] and log.request_id == analyst["X-Request-ID"] for log in logs)
        assert all(log.entity_id for log in business_logs)
        assert json.loads(business_logs[4].payload)["before"]["note"] == "đã gọi hỏi thăm"
        assert json.loads(business_logs[4].payload)["after"]["note"] == "đang xem xét gia hạn"
        assert [(log.action, log.entity_type, log.entity_id) for log in failure_logs] == [
            ("watchlist.delete_watchlist_item", "endpoint", None),
            ("watchlist.get_watchlist", "endpoint", None),
        ]
        for log, method, endpoint in zip(failure_logs, ("DELETE", "GET"), (
            "/api/v1/watchlists/{id}/items/{company_id}", "/api/v1/watchlists/{id}",
        ), strict=True):
            payload = json.loads(log.payload)
            assert set(payload) == {"method", "endpoint", "status_code", "duration_ms"}
            assert (payload["method"], payload["endpoint"], payload["status_code"]) == (method, endpoint, 404)
            assert payload["duration_ms"] >= 0
        assert len(session.scalars(select(WatchlistItem)).all()) == 2


def test_watchlist_ownership_covers_collection_detail_changes_and_mutations(working_list):
    client, headers, _, companies = working_list
    path = create_watchlist(client, headers["analyst"])
    add_item(client, path, headers["analyst"], "AAA")
    item_path = f"{path}/items/{companies['AAA']}"
    assert client.get(WATCHLISTS).status_code == 401
    assert client.get(f"{WATCHLISTS}/assigned").status_code == 401
    assert client.get(WATCHLISTS, headers=headers["second"]).json() == []
    assert client.get(WATCHLISTS, headers=headers["admin"]).json() == []
    for method, url, payload in (
        ("GET", WATCHLISTS, None),
        ("GET", f"{WATCHLISTS}/assigned", None),
        ("GET", path, None),
        ("POST", f"{path}/ack-view", None),
        ("GET", f"{path}/changes", None),
        ("POST", f"{path}/items", {"ticker": "BBB"}),
        ("PATCH", item_path, {"note": "x"}),
    ):
        assert client.request(method, url, headers=headers["viewer"], json=payload).status_code == (200 if url in (WATCHLISTS, f"{WATCHLISTS}/assigned") else 404)
    for role in ("second", "admin"):
        for url in (path, f"{path}/changes"):
            assert client.get(url, headers=headers[role]).status_code == 404
        assert client.post(f"{path}/ack-view", headers=headers[role]).status_code == 404
    for method, url, payload in [
        ("PATCH", path, {"name": "Changed"}),
        ("DELETE", path, None),
        ("POST", f"{path}/items", {"ticker": "BBB"}),
        ("PATCH", item_path, {"note": "Unauthorized"}),
        ("DELETE", item_path, None),
    ]:
        for role, status_code in (("second", 404), ("viewer", 404), ("admin", 404)):
            assert client.request(method, url, headers=headers[role], json=payload).status_code == status_code
    assert client.post(WATCHLISTS, headers=headers["viewer"], json={"name": "Member list"}).status_code == 201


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
            score(companies["AAA"], before, 0.25, year=2024),
            score(companies["AAA"], after, 0.75, "test-v1", year=2025),
            score(companies["AAA"], after, 0.00, "v3", year=2024),
            score(companies["BBB"], before, 0.30, year=2024),
            score(companies["BBB"], after, 0.30, "test-v1", year=2025, threshold=0.25),
            score(companies["CCC"], before, 0.25, year=2024),
            score(companies["CCC"], after, 0.25, "test-v1", year=2025),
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
        session.add(score(companies["AAA"], datetime(2025, 1, 1), 0.25, year=2024))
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
    first_repeat = client.get(path, headers=analyst).json()
    assert first["previous_viewed_at"] is None and first_repeat["previous_viewed_at"] is None
    assert first["items"][0]["score_changed"] is False
    assert [alert["rule_name"] for alert in first["items"][0]["new_alerts"]] == ["Hạn mức"]
    assert [alert["rule_name"] for alert in first_repeat["items"][0]["new_alerts"]] == ["Hạn mức"]
    first_ack = client.post(f"{path}/ack-view", headers=analyst).json()
    assert first_ack["previous_viewed_at"] is None
    assert client.post(f"{path}/ack-view", headers=admin).status_code == 404

    changed_at = datetime.fromisoformat(first_ack["viewed_at"]).replace(tzinfo=None) + timedelta(microseconds=1)
    with client.app.state.session_factory.begin() as session:
        session.add_all([
            score(companies["AAA"], changed_at, 0.75, "test-v1", year=2025),
            score(companies["BBB"], changed_at, 0.125, "test-v1", year=2025),
            Alert(rule_id=alert_rule_id, company_id=companies["AAA"], severity="high", payload='{"signal":"new"}'),
        ])
    assert [item["ticker"] for item in client.get(f"{path}/changes", headers=analyst).json()["items"]] == ["AAA", "BBB"]
    second = client.get(path, headers=analyst).json()
    second_repeat = client.get(path, headers=analyst).json()
    assert second["previous_viewed_at"] == first_ack["viewed_at"]
    assert second_repeat["previous_viewed_at"] == first_ack["viewed_at"]
    assert second["items"][0]["score_delta"] == 0.5
    assert second["items"][0]["risk_level_changed"] is True
    assert second["items"][0]["new_alerts"][0]["payload"] == {"signal": "new"}
    assert second_repeat["items"][0]["new_alerts"] == second["items"][0]["new_alerts"]
    assert second["items"][1]["score_changed"] is True
    assert second["items"][1]["previous_score"] is None
    assert second["items"][1]["score_delta"] is None
    assert client.post(f"{path}/ack-view", headers=analyst).status_code == 200
    third = client.get(path, headers=analyst).json()
    assert third["items"][0]["score_changed"] is False
    assert third["items"][0]["new_alerts"] == []
    assert client.get(path, headers=admin).status_code == 404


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
    first = client.post(f"{path}/ack-view", headers=analyst).json()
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


def test_compare_scores_marks_basis_changed_across_model_versions_and_assignable_rbac(working_list):
    from app.modules.watchlist.schemas import ScoreSnapshot
    from app.modules.watchlist.service import compare_scores

    prev = ScoreSnapshot(
        fiscal_year=2024, scored_at=datetime(2025, 1, 1), score=0.2,
        prediction=0, threshold=0.7, model_version="v1", risk_level="low",
    )
    curr = ScoreSnapshot(
        fiscal_year=2025, scored_at=datetime(2026, 1, 1), score=0.8,
        prediction=1, threshold=0.5, model_version="test-v1", risk_level="high",
    )
    comp = compare_scores(curr, prev, has_baseline=True)
    assert comp.basis_changed is True
    assert comp.score_delta is None
    assert comp.score_changed is False
    assert comp.risk_level_changed is True

    client, headers, _, _ = working_list
    assert client.get("/api/v1/users/assignable").status_code == 401
    assert client.get("/api/v1/users/assignable", headers=headers["viewer"]).status_code == 200
    for role in ("analyst", "admin"):
        res = client.get("/api/v1/users/assignable", headers=headers[role])
        assert res.status_code == 200
        rows = res.json()
        assert len(rows) >= 3
        assert all(set(row) == {"id", "full_name", "role"} for row in rows)


def test_watchlist_accepts_legacy_member_assignee_and_limits_assignee_patch(working_list):
    client, headers, users, companies = working_list
    analyst = headers["analyst"]
    second = headers["second"]
    path = create_watchlist(client, analyst)
    inactive_path = create_watchlist(client, analyst)
    assert client.post(
        f"{path}/items", headers=analyst, json={"ticker": "CCC", "assigned_to": users["viewer"]},
    ).status_code == 201

    item_a = add_item(client, path, analyst, "AAA", note="Initial note", assigned_to=users["second"])
    add_item(client, path, analyst, "BBB", assigned_to=users["admin"])
    add_item(client, inactive_path, analyst, "CCC", assigned_to=users["second"])
    assert client.delete(inactive_path, headers=analyst).status_code == 204

    assert client.patch(
        f"{path}/items/{companies['AAA']}", headers=analyst, json={"assigned_to": users["viewer"]},
    ).status_code == 200
    assert client.patch(f"{path}/items/{companies['AAA']}", headers=analyst, json={"assigned_to": users["second"]}).status_code == 200

    with client.app.state.session_factory.begin() as session:
        session.add(score(companies["AAA"], datetime(2025, 6, 1), 0.75))

    assigned = client.get(f"{WATCHLISTS}/assigned", headers=second)
    assert assigned.status_code == 200, assigned.text
    rows = assigned.json()
    assert len(rows) == 1
    assert rows[0]["id"] == item_a["id"]
    assert rows[0]["ticker"] == "AAA"
    assert rows[0]["watchlist_name"] == "Khách hàng vay Q4/2026"
    assert rows[0]["owner_id"] == users["analyst"]
    assert rows[0]["owner_name"] == "Test analyst"
    assert rows[0]["latest_score"]["score"] == 0.75
    assert rows[0]["latest_score"]["risk_level"] == "high"

    assert client.get(f"{WATCHLISTS}/assigned", headers=headers["viewer"]).status_code == 200

    # Assignee can update status and note, but not assigned_to
    updated = client.patch(
        f"{path}/items/{companies['AAA']}",
        headers=second | {"X-Request-ID": "assignee-patch-ok"},
        json={"status": "under_review", "note": "Đã gọi CFO"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "under_review"
    assert updated.json()["note"] == "Đã gọi CFO"
    assert updated.json()["assigned_to"] == users["second"]

    for payload in (
        {"assigned_to": None},
        {"assigned_to": users["admin"]},
        {"note": "hijack", "assigned_to": users["second"]},
    ):
        assert client.patch(f"{path}/items/{companies['AAA']}", headers=second, json=payload).status_code == 403

    # Assignee still cannot view full watchlist or mutate list/other items
    assert client.get(path, headers=second).status_code == 404
    assert client.patch(f"{path}/items/{companies['BBB']}", headers=second, json={"note": "x"}).status_code == 404


def test_watchlist_update_returns_real_kpi_stats_and_scopes_alerts_per_watchlist(working_list):
    client, headers, users, companies = working_list
    analyst = headers["analyst"]
    wl1_resp = client.post(WATCHLISTS, headers=analyst, json={"name": "WL One"}).json()
    wl2_resp = client.post(WATCHLISTS, headers=analyst, json={"name": "WL Two"}).json()
    wl1_id, wl2_id = wl1_resp["id"], wl2_resp["id"]
    for ticker in ("AAA", "BBB", "CCC"):
        add_item(client, f"{WATCHLISTS}/{wl1_id}", analyst, ticker)
    add_item(client, f"{WATCHLISTS}/{wl2_id}", analyst, "AAA")

    with client.app.state.session_factory.begin() as session:
        session.add_all([
            score(companies["AAA"], datetime(2025, 6, 1), 0.75),   # high
            score(companies["BBB"], datetime(2025, 6, 1), 0.30),   # medium
            score(companies["CCC"], datetime(2025, 6, 1), 0.10),   # low
        ])
        r_wl1 = AlertRule(
            name="WL1 only", rule_type="score_threshold", config='{"threshold":0.5}',
            owner_id=users["analyst"], watchlist_id=wl1_id,
        )
        r_all = AlertRule(
            name="Global rule", rule_type="score_threshold", config='{"threshold":0.5}',
            owner_id=users["analyst"], watchlist_id=None,
        )
        session.add_all([r_wl1, r_all])
        session.flush()
        session.add_all([
            Alert(rule_id=r_wl1.id, company_id=companies["AAA"], severity="warning", payload="{}"),
            Alert(rule_id=r_all.id, company_id=companies["AAA"], severity="critical", payload="{}"),
        ])

    patched = client.patch(f"{WATCHLISTS}/{wl1_id}", headers=analyst, json={"name": "WL One Renamed"})
    assert patched.status_code == 200, patched.text
    summary = patched.json()
    assert summary["name"] == "WL One Renamed"
    assert summary["item_count"] == 3
    assert summary["high_risk_count"] == 1
    assert summary["medium_risk_count"] == 1
    assert summary["low_risk_count"] == 1
    assert summary["unread_alert_count"] == 2

    listed = {row["id"]: row for row in client.get(WATCHLISTS, headers=analyst).json()}
    assert listed[wl1_id]["unread_alert_count"] == 2
    assert listed[wl2_id]["unread_alert_count"] == 1

    wl2_detail = client.get(f"{WATCHLISTS}/{wl2_id}", headers=analyst).json()
    assert wl2_detail["unread_alert_count"] == 1
    assert [a["rule_name"] for a in wl2_detail["items"][0]["new_alerts"]] == ["Global rule"]
