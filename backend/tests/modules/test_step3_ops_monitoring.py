import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine, select
from sqlalchemy.dialects.mssql import BIT, DATETIME2
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user, get_db_session
from app.core.security import hash_password
from app.db.base import Base, _json_is_valid, utc_timestamp
from app.main import create_app
from app.modules.alerts.models import Alert, AlertRule
from app.modules.alerts.router import router as alerts_router
from app.modules.alerts.schemas import AlertSummary
from app.modules.alerts.service import AlertService
from app.modules.audit.models import AuditLog
from app.modules.companies.models import Company
from app.modules.model_versions.models import ModelVersion
from app.modules.scores.models import Score
from app.modules.users.models import User
from app.modules.watchlist.models import Watchlist, WatchlistItem, WatchlistView
from app.modules.watchlist.router import router as watchlist_router
from app.modules.watchlist.schemas import ScorePoint, WatchlistItemDetail, WatchlistSummary
from app.modules.watchlist.service import WatchlistService


@compiles(utc_timestamp, "sqlite")
def _sqlite_utc_timestamp(element, compiler, **kwargs):
    return "CURRENT_TIMESTAMP"


@compiles(_json_is_valid, "sqlite")
def _sqlite_json_is_valid(element, compiler, **kwargs):
    return f"json_valid({compiler.process(element.clauses, **kwargs)})"


@compiles(DATETIME2, "sqlite")
def _sqlite_datetime2(element, compiler, **kwargs):
    return "DATETIME"


@compiles(BIT, "sqlite")
def _sqlite_bit(element, compiler, **kwargs):
    return "BOOLEAN"


@compiles(BigInteger, "sqlite")
def _sqlite_bigint(element, compiler, **kwargs):
    return "INTEGER"


@pytest.fixture
def sqlite_ops_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    tables = [
        User.__table__,
        Company.__table__,
        Score.__table__,
        ModelVersion.__table__,
        AuditLog.__table__,
        Watchlist.__table__,
        WatchlistItem.__table__,
        WatchlistView.__table__,
        AlertRule.__table__,
        Alert.__table__,
    ]
    Base.metadata.create_all(engine, tables=tables)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(engine, tables=tables)
        engine.dispose()


def _seed_ops_data(session: Session):
    pw = hash_password("ops-monitoring-password")
    analyst = User(email="ops-analyst@example.test", full_name="Ops Analyst", role="analyst", hashed_password=pw)
    other = User(email="ops-other@example.test", full_name="Other Analyst", role="analyst", hashed_password=pw)
    admin = User(email="ops-admin@example.test", full_name="Ops Admin", role="admin", hashed_password=pw)
    viewer = User(email="ops-viewer@example.test", full_name="Ops Viewer", role="viewer", hashed_password=pw)
    session.add_all([analyst, other, admin, viewer])
    session.flush()

    companies = {
        ticker: Company(ticker=ticker, name=f"{ticker} Corp", exchange="HOSE")
        for ticker in ("AAA", "BBB", "CCC", "DDD")
    }
    session.add_all(companies.values())
    session.flush()

    # Production scores across 6 years for AAA to test 5-year limit, and varying risk levels.
    base_time = datetime(2025, 1, 1, 10, 0, 0)
    scores = [
        # AAA: 6 years (2019..2024), latest 2024 = 0.72 >= 0.5 (high)
        Score(company_id=companies["AAA"].id, fiscal_year=2019, score=0.10, prediction=False, threshold=0.5, model_version="v1", scored_at=base_time),
        Score(company_id=companies["AAA"].id, fiscal_year=2020, score=0.15, prediction=False, threshold=0.5, model_version="v1", scored_at=base_time),
        Score(company_id=companies["AAA"].id, fiscal_year=2021, score=0.22, prediction=False, threshold=0.5, model_version="v1", scored_at=base_time),
        Score(company_id=companies["AAA"].id, fiscal_year=2022, score=0.31, prediction=False, threshold=0.5, model_version="v1", scored_at=base_time),
        Score(company_id=companies["AAA"].id, fiscal_year=2023, score=0.45, prediction=False, threshold=0.5, model_version="v1", scored_at=base_time),
        Score(company_id=companies["AAA"].id, fiscal_year=2024, score=0.72, prediction=True, threshold=0.5, model_version="v1", scored_at=base_time),
        # Shadow score and other model_version score must be ignored
        Score(company_id=companies["AAA"].id, fiscal_year=2025, score=0.05, prediction=False, threshold=0.5, model_version="v1", run_purpose="shadow", scored_at=base_time),
        Score(company_id=companies["AAA"].id, fiscal_year=2025, score=0.05, prediction=False, threshold=0.5, model_version="v2", scored_at=base_time),
        # BBB: 2024 = 0.30 (medium, between 0.25 and 0.5)
        Score(company_id=companies["BBB"].id, fiscal_year=2024, score=0.30, prediction=False, threshold=0.5, model_version="v1", scored_at=base_time),
        # CCC: 2024 = 0.12 (low, < 0.25)
        Score(company_id=companies["CCC"].id, fiscal_year=2024, score=0.12, prediction=False, threshold=0.5, model_version="v1", scored_at=base_time),
        # DDD: unscored
    ]
    session.add_all(scores)

    wl_main = Watchlist(name="Danh mục chính", description="Theo dõi trọng tâm", owner_id=analyst.id)
    wl_empty = Watchlist(name="Danh mục trống", description=None, owner_id=analyst.id)
    wl_other = Watchlist(name="Danh mục khác", description="Của analyst khác", owner_id=other.id)
    session.add_all([wl_main, wl_empty, wl_other])
    session.flush()

    session.add_all([
        WatchlistItem(watchlist_id=wl_main.id, company_id=companies["AAA"].id, status="new"),
        WatchlistItem(watchlist_id=wl_main.id, company_id=companies["BBB"].id, status="under_review"),
        WatchlistItem(watchlist_id=wl_main.id, company_id=companies["CCC"].id, status="monitoring"),
        WatchlistItem(watchlist_id=wl_main.id, company_id=companies["DDD"].id, status="resolved"),
        WatchlistItem(watchlist_id=wl_other.id, company_id=companies["AAA"].id, status="new"),
    ])

    rule_active = AlertRule(
        name="Vượt ngưỡng 0.5",
        rule_type="score_threshold",
        config=json.dumps({"threshold": 0.5, "severity": "critical"}),
        owner_id=analyst.id,
        watchlist_id=wl_main.id,
        is_active=True,
    )
    rule_inactive = AlertRule(
        name="Quy tắc tắt",
        rule_type="score_change",
        config=json.dumps({"threshold": 0.1, "severity": "warning", "direction": "increase"}),
        owner_id=analyst.id,
        is_active=False,
    )
    rule_deleted = AlertRule(
        name="Quy tắc đã xóa",
        rule_type="score_threshold",
        config=json.dumps({"threshold": 0.4, "severity": "info"}),
        owner_id=analyst.id,
        is_active=False,
        deleted_at=base_time,
    )
    rule_other = AlertRule(
        name="Quy tắc người khác",
        rule_type="score_threshold",
        config=json.dumps({"threshold": 0.5, "severity": "warning"}),
        owner_id=other.id,
        is_active=True,
    )
    session.add_all([rule_active, rule_inactive, rule_deleted, rule_other])
    session.flush()

    session.add_all([
        # Unread + unresolved critical alert for AAA on analyst's rule
        Alert(
            rule_id=rule_active.id,
            company_id=companies["AAA"].id,
            severity="critical",
            payload=json.dumps({"rule_type": "score_threshold", "fiscal_year": 2024, "score": 0.72, "threshold": 0.5}),
            is_read=False,
            triggered_at=base_time,
        ),
        # Read + unresolved warning alert for BBB on analyst's inactive rule (still visible in inbox)
        Alert(
            rule_id=rule_inactive.id,
            company_id=companies["BBB"].id,
            severity="warning",
            payload=json.dumps({"rule_type": "score_change", "fiscal_year": 2024, "score": 0.30, "score_delta": 0.12, "threshold": 0.1}),
            is_read=True,
            triggered_at=base_time + timedelta(minutes=1),
        ),
        # Read + resolved info alert on analyst's deleted rule (still visible in inbox)
        Alert(
            rule_id=rule_deleted.id,
            company_id=companies["CCC"].id,
            severity="info",
            payload=json.dumps({"fiscal_year": 2024}),
            is_read=True,
            acknowledged_by=analyst.id,
            acknowledged_at=base_time + timedelta(minutes=2),
            triggered_at=base_time + timedelta(minutes=2),
        ),
        # Unread + unresolved warning alert owned by other, assigned to analyst -> visible in analyst's AlertSummary!
        Alert(
            rule_id=rule_other.id,
            company_id=companies["AAA"].id,
            severity="warning",
            payload=json.dumps({"fiscal_year": 2024}),
            is_read=False,
            assigned_to=analyst.id,
            triggered_at=base_time + timedelta(minutes=3),
        ),
        # Unassigned alert owned by other -> NOT visible to analyst
        Alert(
            rule_id=rule_other.id,
            company_id=companies["BBB"].id,
            severity="critical",
            payload=json.dumps({"fiscal_year": 2024}),
            is_read=False,
            triggered_at=base_time + timedelta(minutes=4),
        ),
    ])
    session.commit()
    return {
        "analyst": analyst,
        "other": other,
        "admin": admin,
        "viewer": viewer,
        "companies": companies,
        "wl_main": wl_main,
        "wl_empty": wl_empty,
        "wl_other": wl_other,
    }


def test_openapi_includes_b6_b7_schemas_and_alerts_summary_route():
    spec = create_app().openapi()
    assert "/api/v1/alerts/summary" in spec["paths"]
    assert "get" in spec["paths"]["/api/v1/alerts/summary"]

    schemas = spec["components"]["schemas"]
    assert "AlertSummary" in schemas
    assert set(schemas["AlertSummary"]["properties"]) == {
        "total",
        "unread",
        "unresolved",
        "critical_unresolved",
        "warning_unresolved",
        "info_unresolved",
        "active_rules",
    }

    assert "WatchlistSummary" in schemas
    for field in ("item_count", "high_risk_count", "medium_risk_count", "low_risk_count", "unread_alert_count"):
        assert field in schemas["WatchlistSummary"]["properties"]

    assert "recent_scores" in schemas["WatchlistItemDetail"]["properties"]
    score_point_ref = schemas["WatchlistItemDetail"]["properties"]["recent_scores"]["items"]["$ref"].split("/")[-1]
    assert score_point_ref in schemas
    assert set(schemas[score_point_ref]["properties"]) == {"year", "score"}


def test_watchlist_summary_defaults_zero_keep_audit_snapshots_clean():
    summary = WatchlistSummary(
        id=1,
        name="Test",
        description=None,
        owner_id=2,
        created_at=datetime(2025, 1, 1),
        is_active=True,
    )
    assert summary.item_count == 0
    assert summary.high_risk_count == 0
    assert summary.medium_risk_count == 0
    assert summary.low_risk_count == 0
    assert summary.unread_alert_count == 0

    item = WatchlistItemDetail(
        id=1,
        watchlist_id=1,
        company_id=10,
        ticker="AAA",
        company_name="AAA Corp",
        note=None,
        status="new",
        assigned_to=None,
        added_at=datetime(2025, 1, 1),
        updated_at=datetime(2025, 1, 1),
        latest_score=None,
        previous_score=None,
        score_delta=None,
        score_changed=False,
        risk_level_changed=False,
        new_alerts=[],
    )
    assert item.recent_scores == []


def test_b6_watchlist_service_counts_and_recent_scores_sqlite(sqlite_ops_session):
    with sqlite_ops_session() as session:
        seeded = _seed_ops_data(session)
        analyst = seeded["analyst"]
        viewer = seeded["viewer"]
        admin = seeded["admin"]
        wl_main = seeded["wl_main"]
        wl_empty = seeded["wl_empty"]

        # Analyst directory counts (1 aggregated query)
        summaries = WatchlistService(session, analyst, model_version="v1").list_watchlists()
        by_id = {row.id: row for row in summaries}
        assert set(by_id) == {wl_main.id, wl_empty.id}

        main_summary = by_id[wl_main.id]
        assert main_summary.item_count == 4
        assert main_summary.high_risk_count == 1
        assert main_summary.medium_risk_count == 1
        assert main_summary.low_risk_count == 1
        assert main_summary.unread_alert_count == 1

        empty_summary = by_id[wl_empty.id]
        assert (
            empty_summary.item_count,
            empty_summary.high_risk_count,
            empty_summary.medium_risk_count,
            empty_summary.low_risk_count,
            empty_summary.unread_alert_count,
        ) == (0, 0, 0, 0, 0)

        # Viewer sees empty list
        assert WatchlistService(session, viewer, model_version="v1").list_watchlists() == []

        # Admin also sees only their own watchlists (strict personal ownership)
        admin_summaries = WatchlistService(session, admin, model_version="v1").list_watchlists()
        assert admin_summaries == []

        # Detail includes summary counts + up to 5 recent_scores sorted ascending
        detail = WatchlistService(session, analyst, model_version="v1").detail(wl_main.id)
        assert detail.item_count == 4
        assert detail.high_risk_count == 1
        assert detail.medium_risk_count == 1
        assert detail.low_risk_count == 1
        assert detail.unread_alert_count == 1

        by_ticker = {item.ticker: item for item in detail.items}
        assert by_ticker["AAA"].recent_scores == [
            ScorePoint(year=2020, score=0.15),
            ScorePoint(year=2021, score=0.22),
            ScorePoint(year=2022, score=0.31),
            ScorePoint(year=2023, score=0.45),
            ScorePoint(year=2024, score=0.72),
        ]
        assert by_ticker["BBB"].recent_scores == [ScorePoint(year=2024, score=0.30)]
        assert by_ticker["DDD"].recent_scores == []

        # PATCH /watchlists/{id} returns full aggregated stats and records them in AuditLog
        from app.modules.watchlist.schemas import WatchlistPatch

        updated = WatchlistService(session, analyst, request_id="req-upd", model_version="v1").update(
            wl_main.id,
            WatchlistPatch(name="Danh mục chính (đã sửa)"),
        )
        assert (
            updated.item_count,
            updated.high_risk_count,
            updated.medium_risk_count,
            updated.low_risk_count,
            updated.unread_alert_count,
        ) == (4, 1, 1, 1, 1)
        audit = session.scalar(select(AuditLog).where(AuditLog.request_id == "req-upd"))
        assert audit is not None
        payload = json.loads(audit.payload)
        assert payload["before"]["item_count"] == 4
        assert payload["after"]["item_count"] == 4
        assert payload["after"]["unread_alert_count"] == 1


def test_b7_alerts_summary_service_sqlite(sqlite_ops_session):
    with sqlite_ops_session() as session:
        seeded = _seed_ops_data(session)
        analyst = seeded["analyst"]
        other = seeded["other"]
        viewer = seeded["viewer"]

        analyst_summary = AlertService(session, analyst).summary()
        assert analyst_summary == AlertSummary(
            total=4,
            unread=2,
            unresolved=3,
            critical_unresolved=1,
            warning_unresolved=2,
            info_unresolved=0,
            active_rules=1,
        )

        other_summary = AlertService(session, other).summary()
        assert other_summary == AlertSummary(
            total=2,
            unread=2,
            unresolved=2,
            critical_unresolved=1,
            warning_unresolved=1,
            info_unresolved=0,
            active_rules=1,
        )

        viewer_summary = AlertService(session, viewer).summary()
        assert viewer_summary == AlertSummary(
            total=0,
            unread=0,
            unresolved=0,
            critical_unresolved=0,
            warning_unresolved=0,
            info_unresolved=0,
            active_rules=0,
        )


def test_b6_b7_fastapi_routes_with_bootstrap_model_state(sqlite_ops_session):
    with sqlite_ops_session() as session:
        seeded = _seed_ops_data(session)
        analyst = seeded["analyst"]
        wl_main = seeded["wl_main"]

    app = FastAPI()
    app.include_router(watchlist_router)
    app.include_router(alerts_router)
    app.state.bootstrap_model = SimpleNamespace(model_version="v1")
    app.state.model = app.state.bootstrap_model
    app.state.active_model_version = None
    app.state.model_lock = __import__("threading").RLock()

    @app.middleware("http")
    async def attach_request_id(request, call_next):
        request.state.request_id = "unit-test-req"
        return await call_next(request)

    def override_db():
        with sqlite_ops_session() as s:
            yield s

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_current_user] = lambda: analyst

    with TestClient(app) as client:
        alert_sum = client.get("/api/v1/alerts/summary")
        assert alert_sum.status_code == 200, alert_sum.text
        assert alert_sum.json() == {
            "total": 4,
            "unread": 2,
            "unresolved": 3,
            "critical_unresolved": 1,
            "warning_unresolved": 2,
            "info_unresolved": 0,
            "active_rules": 1,
        }

        lists_res = client.get("/api/v1/watchlists")
        assert lists_res.status_code == 200, lists_res.text
        lists_body = {row["id"]: row for row in lists_res.json()}
        assert lists_body[wl_main.id]["item_count"] == 4
        assert lists_body[wl_main.id]["high_risk_count"] == 1
        assert lists_body[wl_main.id]["unread_alert_count"] == 1

        detail_res = client.get(f"/api/v1/watchlists/{wl_main.id}")
        assert detail_res.status_code == 200, detail_res.text
        detail_body = detail_res.json()
        assert detail_body["item_count"] == 4
        assert len(detail_body["items"][0]["recent_scores"]) == 5


def test_b6_b7_sql_server_integration(seeded_settings, database, login):
    tables = [model.__table__ for model in (Watchlist, WatchlistItem, WatchlistView, AlertRule, Alert)]
    Base.metadata.create_all(database, tables=tables)
    try:
        with TestClient(create_app(seeded_settings)) as client:
            analyst_session = login(client, "analyst")
            analyst_headers = {"Authorization": f"Bearer {analyst_session['access_token']}"}
            analyst_id = analyst_session["user_info"]["id"]

            with client.app.state.session_factory.begin() as session:
                c1 = Company(ticker="OPS1", name="OPS One", exchange="HOSE")
                c2 = Company(ticker="OPS2", name="OPS Two", exchange="HNX")
                session.add_all([c1, c2])
                session.flush()
                for yr, val in ((2020, 0.1), (2021, 0.2), (2022, 0.3), (2023, 0.4), (2024, 0.6), (2025, 0.8)):
                    session.add(Score(
                        company_id=c1.id, fiscal_year=yr, score=val, prediction=val >= 0.5,
                        threshold=0.5, model_version="test-v1", scored_at=datetime(2025, 6, 1),
                    ))
                session.add(Score(
                    company_id=c2.id, fiscal_year=2025, score=0.3, prediction=False,
                    threshold=0.5, model_version="test-v1", scored_at=datetime(2025, 6, 1),
                ))
                rule = AlertRule(
                    name="High risk rule", rule_type="score_threshold",
                    config=json.dumps({"threshold": 0.5, "severity": "critical"}),
                    owner_id=analyst_id, is_active=True,
                )
                session.add(rule)
                session.flush()
                session.add(Alert(
                    rule_id=rule.id, company_id=c1.id, severity="critical",
                    payload=json.dumps({"fiscal_year": 2025, "score": 0.8, "threshold": 0.5}),
                    is_read=False,
                ))

            wl_resp = client.post("/api/v1/watchlists", headers=analyst_headers, json={"name": "SQL Watchlist"})
            assert wl_resp.status_code == 201
            wl_id = wl_resp.json()["id"]
            assert client.post(f"/api/v1/watchlists/{wl_id}/items", headers=analyst_headers, json={"ticker": "OPS1"}).status_code == 201
            assert client.post(f"/api/v1/watchlists/{wl_id}/items", headers=analyst_headers, json={"ticker": "OPS2"}).status_code == 201

            list_resp = client.get("/api/v1/watchlists", headers=analyst_headers)
            assert list_resp.status_code == 200
            item = list_resp.json()[0]
            assert item["item_count"] == 2
            assert item["high_risk_count"] == 1
            assert item["medium_risk_count"] == 1
            assert item["low_risk_count"] == 0
            assert item["unread_alert_count"] == 1

            detail_resp = client.get(f"/api/v1/watchlists/{wl_id}", headers=analyst_headers)
            assert detail_resp.status_code == 200
            detail = detail_resp.json()
            assert len(detail["items"][0]["recent_scores"]) == 5
            assert [pt["year"] for pt in detail["items"][0]["recent_scores"]] == [2021, 2022, 2023, 2024, 2025]

            sum_resp = client.get("/api/v1/alerts/summary", headers=analyst_headers)
            assert sum_resp.status_code == 200
            assert sum_resp.json() == {
                "total": 1,
                "unread": 1,
                "unresolved": 1,
                "critical_unresolved": 1,
                "warning_unresolved": 0,
                "info_unresolved": 0,
                "active_rules": 1,
            }
    finally:
        Base.metadata.drop_all(database, tables=tables)
