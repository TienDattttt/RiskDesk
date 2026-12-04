import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import RedisError
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.mssql import BIT, DATETIME2
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user, get_db_session
from app.db.base import Base, _json_is_valid, utc_timestamp
from app.main import create_app
from app.modules.analytics.router import _active_model_info
from app.modules.analytics.schemas import CompanyFinancialYear, MarketAnalytics
from app.modules.analytics.service import company_analytics, market_analytics
from app.modules.companies.models import Company, FinancialFeature
from app.modules.model_versions.models import ModelVersion
from app.modules.portfolio.schemas import Mover, TransitionCell, Transitions, TrendPoint
from app.modules.portfolio.service import PortfolioService
from app.modules.scores.models import Score


@compiles(DATETIME2, "sqlite")
def _sqlite_datetime2(element, compiler, **kwargs):
    return "DATETIME"


@compiles(BIT, "sqlite")
def _sqlite_bit(element, compiler, **kwargs):
    return "BOOLEAN"


@compiles(utc_timestamp, "sqlite")
def _sqlite_utc_timestamp(element, compiler, **kwargs):
    return "CURRENT_TIMESTAMP"


@compiles(_json_is_valid, "sqlite")
def _sqlite_json_valid(element, compiler, **kwargs):
    return f"json_valid({compiler.process(element.clauses, **kwargs)})"


def _sqlite_json_value(raw: str | None, path: str) -> str | None:
    if not raw or not path.startswith("$."):
        return None
    try:
        cur = json.loads(raw)
    except ValueError:
        return None
    for part in path[2:].split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur if isinstance(cur, str) else None


class InMemoryRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.setex_calls: list[tuple[str, int, str]] = []

    def get(self, key: str) -> str | None:
        return self.store.get(key)

    def setex(self, key: str, ttl: int, value: str) -> None:
        self.setex_calls.append((key, ttl, value))
        self.store[key] = value


class BrokenRedis:
    def get(self, key: str) -> str | None:
        raise RedisError("redis unavailable")

    def setex(self, key: str, ttl: int, value: str) -> None:
        raise RedisError("redis unavailable")


@pytest.fixture
def sqlite_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _register_functions(dbapi_conn, _connection_record):
        dbapi_conn.create_function("json_value", 2, _sqlite_json_value)

    tables = [Company.__table__, FinancialFeature.__table__, Score.__table__, ModelVersion.__table__]
    Base.metadata.create_all(engine, tables=tables)
    try:
        with Session(engine) as session:
            yield session
    finally:
        Base.metadata.drop_all(engine, tables=tables)
        engine.dispose()


def _seed_market_data(session: Session) -> None:
    companies = {
        ticker: Company(ticker=ticker, name=f"Company {ticker}", exchange=exchange)
        for ticker, exchange in [("AAA", "HOSE"), ("BBB", "HOSE"), ("CCC", "HNX"), ("DDD", "HNX")]
    }
    session.add_all(companies.values())
    session.flush()

    for ticker, year, ebit, interest, equity in [
        ("AAA", 2024, 15.0, 5.0, 60.0),
        ("AAA", 2025, 2.0, 8.0, 40.0),
        ("BBB", 2024, 3.0, 9.0, 30.0),
        ("BBB", 2025, 20.0, 4.0, 70.0),
        ("CCC", 2024, 8.0, 6.0, 50.0),
        ("CCC", 2025, 4.0, 6.0, 45.0),
        ("DDD", 2025, 12.0, 3.0, 65.0),
    ]:
        session.add(FinancialFeature(
            company_id=companies[ticker].id,
            fiscal_year=year,
            feature_data=json.dumps({
                "total_assets": 100.0,
                "reported_financials": {
                    "entity_type": "non_financial",
                    "exchange": companies[ticker].exchange,
                    "total_assets": 100.0,
                    "current_assets": 40.0,
                    "current_liabilities": 20.0,
                    "liabilities": 100.0 - equity,
                    "equity": equity,
                    "retained_earnings": 10.0,
                    "ebit": ebit,
                    "interest_expense": interest,
                    "net_income": ebit - interest,
                },
            }),
        ))

    # Threshold = 0.5 -> low < 0.25, medium in [0.25, 0.5), high >= 0.5
    rows = [
        ("AAA", 2024, 0.10, "v1", "production", False),  # low
        ("BBB", 2024, 0.70, "v1", "production", True),   # high
        ("CCC", 2024, 0.30, "v1", "production", False),  # medium
        ("AAA", 2025, 0.80, "v1", "production", True),   # low -> high
        ("BBB", 2025, 0.20, "v1", "production", False),  # high -> low
        ("CCC", 2025, 0.60, "v1", "production", True),   # medium -> high
        ("DDD", 2025, 0.35, "v1", "production", False),  # medium (no 2024)
        # Different version in 2025 only -> excluded when same_basis=True
        ("DDD", 2024, 0.15, "v0", "production", False),
        # Shadow run -> must always be excluded
        ("AAA", 2025, 0.05, "v2-shadow", "shadow", False),
    ]
    for ticker, year, score, version, purpose, shortfall in rows:
        session.add(Score(
            company_id=companies[ticker].id,
            fiscal_year=year,
            score=score,
            threshold=0.5,
            prediction=score >= 0.5,
            model_version=version,
            run_purpose=purpose,
            current_interest_shortfall=shortfall,
            scored_at=datetime(2026, 1, 2 if purpose == "shadow" else 1),
        ))
    session.commit()


def test_b1_b2_b3_schemas_and_openapi_contract():
    trend_pt = TrendPoint(year=2025, high_risk_count=3, total_companies=10)
    assert trend_pt.low_risk_count == 0
    assert trend_pt.medium_risk_count == 0

    mover = Mover(
        ticker="FPT", name="FPT", exchange="HOSE", score=0.7, previous_score=0.2,
        delta=0.5, model_version="v1", previous_model_version="v1", risk_level="high",
    )
    assert mover.previous_risk_level is None

    market_empty = MarketAnalytics(
        year=None, available_years=[], timeline=[], exchange_history=[], histogram=[], companies=[],
    )
    assert market_empty.ml_threshold is None
    assert market_empty.model_version is None

    spec = create_app().openapi()
    assert "/api/v1/portfolio/transitions" in spec["paths"]
    transitions_op = spec["paths"]["/api/v1/portfolio/transitions"]["get"]
    param_names = {p["name"] for p in transitions_op["parameters"]}
    assert {"year", "same_basis"} <= param_names

    schemas = spec["components"]["schemas"]
    assert {"low_risk_count", "medium_risk_count", "high_risk_count", "total_companies"} <= set(
        schemas["TrendPoint"]["properties"]
    )
    assert "previous_risk_level" in schemas["Mover"]["properties"]
    assert {
        "year", "previous_year", "same_basis", "total", "upgraded_to_high", "improved_from_high", "unchanged", "cells",
    } <= set(schemas["Transitions"]["properties"])
    assert {"ml_threshold", "model_version"} <= set(schemas["MarketAnalytics"]["properties"])
    assert {"threshold", "current_interest_shortfall"} <= set(schemas["CompanyFinancialYear"]["properties"])


def test_b1_trend_populates_three_bands_and_uses_v2_cache(sqlite_session):
    _seed_market_data(sqlite_session)
    redis = InMemoryRedis()
    service = PortfolioService(sqlite_session, redis, model_version="v1")

    result = service.trend(years=2)
    assert [(pt.year, pt.low_risk_count, pt.medium_risk_count, pt.high_risk_count, pt.total_companies) for pt in result.items] == [
        (2024, 1, 1, 1, 3),
        (2025, 1, 1, 2, 4),
    ]
    assert len(redis.setex_calls) == 1
    cache_key = redis.setex_calls[0][0]
    assert ":trend-v2:2" in cache_key

    # Second call reads from v2 cache cleanly
    cached = service.trend(years=2)
    assert cached == result


def test_b2_movers_and_transitions_reconcile_and_handle_edge_cases(sqlite_session):
    _seed_market_data(sqlite_session)
    redis = InMemoryRedis()
    service = PortfolioService(sqlite_session, redis, model_version="v1")

    worse = service.movers(2025, "worse", 10, same_basis=True)
    assert [(m.ticker, m.previous_risk_level, m.risk_level, round(m.delta, 3)) for m in worse.items] == [
        ("AAA", "low", "high", 0.7),
        ("CCC", "medium", "high", 0.3),
    ]
    assert any(":movers-v3:" in key for key, _, _ in redis.setex_calls)

    better = service.movers(2025, "better", 10, same_basis=True)
    assert [(m.ticker, m.previous_risk_level, m.risk_level, round(m.delta, 3)) for m in better.items] == [
        ("BBB", "high", "low", -0.5),
    ]

    trans = service.transitions(2025, same_basis=True)
    assert trans.year == 2025
    assert trans.previous_year == 2024
    assert trans.same_basis is True
    assert trans.total == 3
    assert trans.upgraded_to_high == 2  # AAA (low->high), CCC (medium->high)
    assert trans.improved_from_high == 1  # BBB (high->low)
    assert trans.unchanged == 0
    assert len(trans.cells) == 9
    cell_map = {(c.from_level, c.to_level): c for c in trans.cells}
    assert cell_map[("low", "high")].count == 1
    assert cell_map[("low", "high")].percent == pytest.approx(100 / 3)
    assert cell_map[("medium", "high")].count == 1
    assert cell_map[("high", "low")].count == 1
    assert any(":transitions-v1:2025:True" in key for key, _, _ in redis.setex_calls)

    # Edge cases: year=1 and empty model_version
    year_one = service.transitions(1, same_basis=True)
    assert year_one.previous_year is None and year_one.total == 0 and year_one.cells == []

    # Cache failure falls back cleanly to SQL
    broken_service = PortfolioService(sqlite_session, BrokenRedis(), model_version="v1")
    assert broken_service.transitions(2025, same_basis=True).total == 3


def test_b2_transitions_http_endpoint_via_dependency_overrides(sqlite_session):
    _seed_market_data(sqlite_session)
    app = create_app()
    app.state.redis = InMemoryRedis()
    app.state.bootstrap_model = SimpleNamespace(model_version="v1", threshold=0.5)
    app.state.model = app.state.bootstrap_model
    app.state.active_model_version = None

    def override_db():
        yield sqlite_session

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1, role="viewer", is_active=True)

    with TestClient(app, raise_server_exceptions=True) as client:
        # Ensure our in-memory test state is active after app lifespan
        app.state.redis = InMemoryRedis()
        app.state.bootstrap_model = SimpleNamespace(model_version="v1", threshold=0.5)
        app.state.model = app.state.bootstrap_model
        app.state.active_model_version = None

        resp = client.get("/api/v1/portfolio/transitions?year=2025&same_basis=true")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["total"] == 3
        assert body["upgraded_to_high"] == 2
        assert body["improved_from_high"] == 1

        market_resp = client.get("/api/v1/analytics/market?year=2025")
        assert market_resp.status_code == 200, market_resp.text
        market_body = market_resp.json()
        assert market_body["model_version"] == "v1"
        assert market_body["ml_threshold"] == 0.5

        comp_resp = client.get("/api/v1/analytics/companies/AAA?years=5")
        assert comp_resp.status_code == 200, comp_resp.text
        comp_years = {r["year"]: r for r in comp_resp.json()["years"]}
        assert comp_years[2024]["threshold"] == 0.5
        assert comp_years[2024]["current_interest_shortfall"] is False
        assert comp_years[2025]["threshold"] == 0.5
        assert comp_years[2025]["current_interest_shortfall"] is True


def test_b3_analytics_service_and_bootstrap_fallback(sqlite_session):
    _seed_market_data(sqlite_session)
    market = market_analytics(sqlite_session, 2025, 5, None, model_version="v1", ml_threshold=0.5)
    assert market.ml_threshold == 0.5
    assert market.model_version == "v1"

    comp = company_analytics(sqlite_session, "AAA", 5, None, model_version="v1")
    by_year = {row.year: row for row in comp.years}
    assert by_year[2024].threshold == 0.5
    assert by_year[2024].current_interest_shortfall is False
    assert by_year[2025].threshold == 0.5
    assert by_year[2025].current_interest_shortfall is True

    # _active_model_info resolves bootstrap model when DB has no ModelVersion row
    fake_request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                model_lock=__import__("threading").RLock(),
                models={},
                bootstrap_model=SimpleNamespace(model_version="v1", threshold=0.42),
                model=None,
                active_model_version=None,
                session_factory=None,
            )
        )
    )
    version, threshold = _active_model_info(fake_request, sqlite_session)
    assert (version, threshold) == ("v1", 0.42)


def test_step3_market_overview_real_db_integration(seeded_settings, login):
    with TestClient(create_app(seeded_settings)) as client:
        for key in client.app.state.redis.scan_iter(match="portfolio:*"):
            client.app.state.redis.delete(key)
        with client.app.state.session_factory.begin() as session:
            aaa = Company(ticker="AAA", name="Company AAA", exchange="HOSE")
            bbb = Company(ticker="BBB", name="Company BBB", exchange="HNX")
            session.add_all([aaa, bbb])
            session.flush()
            for comp, year, score, shortfall in [
                (aaa, 2024, 0.15, False),
                (aaa, 2025, 0.85, True),
                (bbb, 2024, 0.75, True),
                (bbb, 2025, 0.25, False),
            ]:
                session.add(Score(
                    company_id=comp.id, fiscal_year=year, score=score, threshold=0.5,
                    prediction=score >= 0.5, model_version="test-v1", run_purpose="production",
                    current_interest_shortfall=shortfall, scored_at=datetime(2026, 1, 1),
                ))

        viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}

        trend = client.get("/api/v1/portfolio/trend?years=2", headers=viewer)
        assert trend.status_code == 200, trend.text
        pts = {pt["year"]: pt for pt in trend.json()["items"]}
        assert pts[2024]["low_risk_count"] == 1 and pts[2024]["high_risk_count"] == 1
        assert pts[2025]["medium_risk_count"] == 1 and pts[2025]["high_risk_count"] == 1

        movers = client.get("/api/v1/portfolio/movers?year=2025&direction=worse&same_basis=true", headers=viewer)
        assert movers.status_code == 200, movers.text
        assert movers.json()["items"][0]["previous_risk_level"] == "low"
        assert movers.json()["items"][0]["risk_level"] == "high"

        transitions = client.get("/api/v1/portfolio/transitions?year=2025&same_basis=true", headers=viewer)
        assert transitions.status_code == 200, transitions.text
        tbody = transitions.json()
        assert tbody["total"] == 2
        assert tbody["upgraded_to_high"] == 1
        assert tbody["improved_from_high"] == 1

        market = client.get("/api/v1/analytics/market?year=2025", headers=viewer)
        assert market.status_code == 200, market.text
        assert market.json()["model_version"] == "test-v1"
        assert market.json()["ml_threshold"] == 0.7

        comp = client.get("/api/v1/analytics/companies/AAA?years=5", headers=viewer)
        assert comp.status_code == 200, comp.text
        assert comp.json()["years"][-1]["threshold"] == 0.5
        assert comp.json()["years"][-1]["current_interest_shortfall"] is True
