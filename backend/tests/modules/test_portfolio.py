import json
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from shutil import copyfile
from socket import socket

import joblib
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from redis import Redis
from sqlalchemy import select

from app.db.base import Base
from app.db.load_universe import Universe, store_universe
from app.main import create_app
from app.modules.alerts.models import Alert, AlertRule
from app.modules.audit.models import AuditLog
from app.modules.companies.models import Company, FinancialFeature
from app.modules.inference.loader import load_bootstrap_model
from app.modules.model_versions.models import ModelVersion
from app.modules.portfolio.service import CACHE_GENERATION_KEY, PortfolioService
from app.modules.reporting.models import Report
from app.modules.scores.models import Score
from app.modules.screening.models import ScreeningView
from app.modules.watchlist.models import Watchlist, WatchlistItem, WatchlistView


PORTFOLIO = "/api/v1/portfolio"


def _clear_portfolio_cache(redis: Redis) -> None:
    for key in redis.scan_iter(match="portfolio:*"):
        redis.delete(key)


@pytest.fixture
def portfolio(seeded_settings, login):
    with TestClient(create_app(seeded_settings)) as client:
        _clear_portfolio_cache(client.app.state.redis)
        try:
            with client.app.state.session_factory.begin() as session:
                companies = {
                    ticker: Company(ticker=ticker, name=ticker, exchange=exchange)
                    for ticker, exchange in [("AAA", "HOSE"), ("BBB", "HOSE"), ("CCC", "HOSE"),
                                             ("DDD", "HNX"), ("EEE", "HNX"), ("FFF", "HOSE")]
                }
                session.add_all(companies.values())
                session.flush()
                for ticker, year, values in [
                    ("AAA", 2025, {"total_assets": 100, "industry": "  Energy  ", "reported_financials": {"entity_type": "non_financial"}}),
                    ("BBB", 2025, {"total_assets": "200", "industry": "Energy", "reported_financials": {"entity_type": "non_financial"}}),
                    ("CCC", 2025, {"total_assets": 200, "reported_financials": {"entity_type": "non_financial"}}),
                    ("DDD", 2025, {"total_assets": 20, "industry": "   ", "reported_financials": {"entity_type": "non_financial"}}),
                    ("EEE", 2025, {"total_assets": "missing", "reported_financials": {"entity_type": "non_financial"}}),
                    ("FFF", 2025, {"total_assets": 400, "reported_financials": {"entity_type": "non_financial"}}),
                    ("AAA", 2024, {"total_assets": 80, "reported_financials": {"entity_type": "non_financial"}}),
                ]:
                    session.add(FinancialFeature(
                        company_id=companies[ticker].id, fiscal_year=year, feature_data=json.dumps(values),
                    ))
                for ticker, year, score, version, purpose in [
                    ("AAA", 2022, 0.4, "test-v1", "production"),
                    ("AAA", 2024, 0.125, "test-v1", "production"),
                    ("BBB", 2024, 0.625, "test-v1", "production"),
                    ("CCC", 2024, 0.25, "test-v1", "production"),
                    ("DDD", 2024, 0.125, "test-v1", "production"),
                    ("AAA", 2025, 0.875, "retired-v0", "production"),
                    ("AAA", 2025, 0.625, "test-v1", "production"),
                    ("BBB", 2025, 0.25, "test-v1", "production"),
                    ("CCC", 2025, 0.625, "test-v1", "production"),
                    ("DDD", 2025, 0.625, "test-v1", "production"),
                    ("EEE", 2025, 0.125, "test-v1", "production"),
                    ("FFF", 2025, 0.99, "test-v1", "shadow"),
                    ("FFF", 2025, 0.95, "staging-v2", "shadow"),
                ]:
                    session.add(Score(
                        company_id=companies[ticker].id, fiscal_year=year, score=score, threshold=0.5,
                        prediction=score >= 0.5, model_version=version, run_purpose=purpose,
                        scored_at=datetime(2026, 1, 2 if version != "test-v1" or purpose == "shadow" else 1),
                    ))
            viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}
            yield client, viewer
        finally:
            _clear_portfolio_cache(client.app.state.redis)


def test_summary_uses_active_production_score_and_caches_in_real_redis(portfolio):
    client, viewer = portfolio
    response = client.get(f"{PORTFOLIO}/summary", headers=viewer)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["year"] == 2025
    assert result["total_companies"] == 5
    assert result["risk_levels"] == {
        "high": {"count": 3, "percent": 60}, "medium": {"count": 1, "percent": 20},
        "low": {"count": 1, "percent": 20},
    }
    assert result["previous_year"]["year"] == 2024
    assert result["previous_year"]["total_companies"] == 4
    assert result["delta"]["total_companies"] == 1
    assert result["delta"]["risk_levels"]["high"] == {"count": 2, "percentage_points": 35}

    cache_keys = list(client.app.state.redis.scan_iter(match="portfolio:v2:*:summary:None"))
    assert len(cache_keys) == 1
    assert not any(key.startswith("portfolio:v2:b'") for key in cache_keys)
    assert 0 < client.app.state.redis.ttl(cache_keys[0]) <= 300
    assert client.get(f"{PORTFOLIO}/summary", headers=viewer).json() == result


def test_distribution_reconciles_with_summary_for_both_groupings(portfolio):
    client, viewer = portfolio
    summary = client.get(f"{PORTFOLIO}/summary?year=2025", headers=viewer).json()
    for group_by, totals in [
        ("exchange", {"HOSE": 3, "HNX": 2}), ("size_bucket", {"small": 1, "medium": 3, None: 1}),
    ]:
        response = client.get(f"{PORTFOLIO}/distribution?year=2025&group_by={group_by}", headers=viewer)
        assert response.status_code == 200, response.text
        groups = response.json()["groups"]
        assert {group["group"]: group["total_companies"] for group in groups} == totals
        assert sum(group["total_companies"] for group in groups) == summary["total_companies"]
        for level, totals_by_risk in summary["risk_levels"].items():
            assert sum(group["risk_levels"][level]["count"] for group in groups) == totals_by_risk["count"]


def test_movers_compare_consecutive_years_on_active_production_basis(portfolio):
    client, viewer = portfolio
    response = client.get(f"{PORTFOLIO}/movers?year=2025&direction=worse&limit=2", headers=viewer)
    assert response.status_code == 200, response.text
    moves = response.json()["items"]
    assert [(item["ticker"], item["delta"]) for item in moves] == [("AAA", 0.5), ("DDD", 0.5)]
    assert (moves[0]["model_version"], moves[0]["previous_model_version"]) == ("test-v1", "test-v1")
    better = client.get(f"{PORTFOLIO}/movers?direction=better", headers=viewer).json()["items"]
    assert [(item["ticker"], item["delta"]) for item in better] == [("BBB", -0.375)]
    assert client.get(f"{PORTFOLIO}/movers?year=2024", headers=viewer).json()["items"] == []
    comparable = client.get(f"{PORTFOLIO}/movers?year=2025&same_basis=true", headers=viewer).json()["items"]
    assert [(item["ticker"], item["delta"]) for item in comparable] == [("AAA", 0.5), ("DDD", 0.5), ("CCC", 0.375)]


def test_trend_and_heatmap_fallback(portfolio):
    client, viewer = portfolio
    trend = client.get(f"{PORTFOLIO}/trend?years=4", headers=viewer).json()
    assert [(row["year"], row["high_risk_count"], row["total_companies"]) for row in trend["items"]] == [
        (2022, 0, 1), (2023, 0, 0), (2024, 1, 4), (2025, 3, 5),
    ]
    heatmap = client.get(f"{PORTFOLIO}/sector-heatmap?year=2025", headers=viewer).json()
    assert heatmap["group_by"] == "industry" and heatmap["fallback_reason"] is None
    assert {group["group"]: group["total_companies"] for group in heatmap["groups"]} == {"Energy": 2, None: 3}
    fallback = client.get(f"{PORTFOLIO}/sector-heatmap?year=2024", headers=viewer).json()
    assert fallback["group_by"] == "size_bucket" and fallback["fallback_reason"] == "no_industry_data"
    assert [group["group"] for group in fallback["groups"]] == ["medium", None]
    assert {group["group"]: group["total_companies"] for group in fallback["groups"]} == {"medium": 1, None: 3}


def test_token_required_and_cache_failure_uses_sql(portfolio):
    client, viewer = portfolio
    for path in ("summary", "distribution", "movers", "trend", "sector-heatmap"):
        assert client.get(f"{PORTFOLIO}/{path}").status_code == 401
    with socket() as endpoint:
        endpoint.bind(("127.0.0.1", 0))
        closed_port = endpoint.getsockname()[1]
    offline_redis = Redis.from_url(
        f"redis://127.0.0.1:{closed_port}/1",
        decode_responses=True,
        socket_connect_timeout=0.5,
        socket_timeout=0.5,
    )
    try:
        # PortfolioService falls back cleanly to SQL on a real Redis connection failure,
        # while auth fail-closed revocation requires app.state.redis to be healthy.
        with client.app.state.session_factory() as session:
            sql_fallback = PortfolioService(session, offline_redis, model_version="test-v1").summary(2022)
        assert sql_fallback.total_companies == 1
        assert sql_fallback.delta is None
        response = client.get(f"{PORTFOLIO}/summary?year=2022", headers=viewer)
        assert response.status_code == 200, response.text
        assert response.json()["total_companies"] == 1
        assert response.json()["delta"] is None
    finally:
        offline_redis.close()


def test_rollback_and_shadow_never_split_brain_across_all_eight_surfaces(seeded_settings, database, login, tmp_path):
    tables = [
        Watchlist.__table__, WatchlistItem.__table__, WatchlistView.__table__,
        AlertRule.__table__, Alert.__table__, ScreeningView.__table__, Report.__table__,
    ]
    Base.metadata.create_all(database, tables=tables)
    storage = tmp_path / "reports"
    settings = seeded_settings.model_copy(update={"reports_storage_path": storage})
    try:
        with TestClient(create_app(settings)) as client:
            _clear_portfolio_cache(client.app.state.redis)
            admin_token = login(client, "admin")["access_token"]
            analyst_token = login(client, "analyst")["access_token"]
            admin = {"Authorization": f"Bearer {admin_token}"}
            analyst = {"Authorization": f"Bearer {analyst_token}"}

            path = settings.model_path
            v2_path = path.with_name("v2.pkl")
            copyfile(path, v2_path)
            payload_v2 = joblib.load(v2_path) | {"model_version": "v2"}
            joblib.dump(payload_v2, v2_path)
            v2_path.with_suffix(".metadata.json").write_text('{"model_version":"v2"}', encoding="utf-8")

            with client.app.state.session_factory.begin() as session:
                v1 = ModelVersion(
                    version="test-v1", model_family="vn_distress", stage="production",
                    artifact_path=path.name, artifact_sha256=sha256(path.read_bytes()).hexdigest(),
                    metrics="{}", feature_names='["leverage","liquidity"]', threshold=0.7,
                    trained_at=datetime(2025, 1, 1), promoted_at=datetime(2025, 1, 1),
                )
                v2 = ModelVersion(
                    version="v2", model_family="vn_distress", stage="staging",
                    artifact_path=v2_path.name, artifact_sha256=sha256(v2_path.read_bytes()).hexdigest(),
                    metrics="{}", feature_names='["leverage","liquidity"]', threshold=0.7,
                    trained_at=datetime(2025, 1, 2),
                )
                aaa = Company(ticker="AAA", name="Company AAA", exchange="HOSE")
                bbb = Company(ticker="BBB", name="Company BBB", exchange="HOSE")
                session.add_all([v1, v2, aaa, bbb])
                session.flush()
                v2_id, aaa_id, bbb_id = v2.id, aaa.id, bbb.id
                for cid, assets, lev in ((aaa_id, 100.0, 0.2), (bbb_id, 200.0, 0.8)):
                    session.add(FinancialFeature(
                        company_id=cid, fiscal_year=2025,
                        feature_data=json.dumps({
                            "total_assets": assets, "leverage": lev, "liquidity": 1.0,
                            "reported_financials": {"entity_type": "non_financial", "exchange": "HOSE"},
                        }),
                    ))
                session.add_all([
                    Score(
                        company_id=aaa_id, fiscal_year=2025, score=0.1, threshold=0.7,
                        prediction=False, model_version="test-v1", run_purpose="production",
                        scored_at=datetime(2026, 1, 1),
                    ),
                    Score(
                        company_id=bbb_id, fiscal_year=2025, score=0.1, threshold=0.7,
                        prediction=False, model_version="test-v1", run_purpose="production",
                        scored_at=datetime(2026, 1, 1),
                    ),
                    Score(
                        company_id=aaa_id, fiscal_year=2025, score=0.9, threshold=0.7,
                        prediction=True, model_version="v2", run_purpose="production",
                        scored_at=datetime(2026, 1, 2),
                    ),
                    Score(
                        company_id=aaa_id, fiscal_year=2025, score=0.99, threshold=0.7,
                        prediction=True, model_version="staging-v3", run_purpose="shadow",
                        scored_at=datetime(2026, 1, 3),
                    ),
                ])

            # Promote v2 and warm Portfolio Redis cache under v2.
            assert client.post(f"/api/v1/admin/model-versions/{v2_id}/promote", headers=admin).status_code == 200
            assert client.get(f"{PORTFOLIO}/summary?year=2025", headers=analyst).json()["risk_levels"]["high"]["count"] == 1

            # Create watchlist before rollback so it is ready.
            wid = client.post("/api/v1/watchlists", headers=analyst, json={"name": "Split Brain"}).json()["id"]
            assert client.post(f"/api/v1/watchlists/{wid}/items", headers=analyst, json={"ticker": "AAA"}).status_code == 201

            # Rollback v2 -> test-v1.
            rb = client.post(f"/api/v1/admin/model-versions/{v2_id}/rollback", headers=admin)
            assert rb.status_code == 200, rb.text
            assert rb.json()["version"] == "test-v1"

            # 1. Portfolio (must NOT return stale v2 cache!)
            summary = client.get(f"{PORTFOLIO}/summary?year=2025", headers=analyst).json()
            assert summary["risk_levels"]["low"]["count"] == 2
            assert summary["risk_levels"]["high"]["count"] == 0

            # 2. Analytics (market + company)
            market = client.get("/api/v1/analytics/market?year=2025", headers=analyst).json()
            aaa_market = next(row for row in market["companies"] if row["ticker"] == "AAA")
            assert (aaa_market["ml_score"], aaa_market["model_version"]) == (0.1, "test-v1")
            comp_analytics = client.get("/api/v1/analytics/companies/AAA?year=2025", headers=analyst).json()
            assert (comp_analytics["years"][-1]["ml_score"], comp_analytics["years"][-1]["model_version"]) == (0.1, "test-v1")

            # 3. Companies (profile + history + peers)
            profile = client.get("/api/v1/companies/AAA", headers=analyst).json()
            assert (profile["score"], profile["model_version"]) == (0.1, "test-v1")
            history = client.get("/api/v1/companies/AAA/score-history", headers=analyst).json()["items"]
            assert [(row["score"], row["model_version"]) for row in history] == [(0.1, "test-v1")]
            peers = client.get("/api/v1/companies/AAA/peers?year=2025", headers=analyst).json()
            assert peers["score"]["model_version"] == "test-v1" and peers["score"]["value"] == 0.1

            # 4. Screening
            ranked = client.get("/api/v1/screening/ranking?year=2025", headers=analyst).json()["items"]
            aaa_screen = next(row for row in ranked if row["ticker"] == "AAA")
            assert (aaa_screen["score"], aaa_screen["model_version"]) == (0.1, "test-v1")

            # 5. Watchlist detail
            wl = client.get(f"/api/v1/watchlists/{wid}", headers=analyst).json()
            assert (wl["items"][0]["latest_score"]["score"], wl["items"][0]["latest_score"]["model_version"]) == (0.1, "test-v1")

            # 6. Company PDF (provenance in report metadata + AuditLog)
            pdf_rep = client.post("/api/v1/reports/company/AAA", headers=analyst)
            assert pdf_rep.status_code == 201, pdf_rep.text
            listed = {r["report_id"]: r for r in client.get("/api/v1/reports", headers=analyst).json()}
            assert listed[pdf_rep.json()["report_id"]]["model_version"] == "test-v1"
            assert listed[pdf_rep.json()["report_id"]]["model_versions"] == ["test-v1"]

            # 7. Watchlist Excel
            wl_rep = client.post(f"/api/v1/reports/watchlist/{wid}", headers=analyst)
            assert wl_rep.status_code == 201, wl_rep.text
            wl_bytes = client.get(wl_rep.json()["download_url"], headers=analyst).content
            wl_sheet = load_workbook(BytesIO(wl_bytes)).active
            wl_cols = [c.value for c in wl_sheet[1]]
            wl_row = dict(zip(wl_cols, next(wl_sheet.iter_rows(min_row=2, values_only=True)), strict=True))
            assert (wl_row["Score"], wl_row["Model version"]) == (0.1, "test-v1")

            # 8. Screening Excel
            sc_rep = client.post(
                "/api/v1/reports/screening", headers=analyst,
                json={"filters": {"year": 2025, "conditions": {"leverage": {"operator": "lt", "value": 0.5}}}},
            )
            assert sc_rep.status_code == 201, sc_rep.text
            sc_bytes = client.get(sc_rep.json()["download_url"], headers=analyst).content
            sc_sheet = load_workbook(BytesIO(sc_bytes)).active
            sc_cols = [c.value for c in sc_sheet[1]]
            sc_row = dict(zip(sc_cols, next(sc_sheet.iter_rows(min_row=2, values_only=True)), strict=True))
            assert (sc_row["Score"], sc_row["Model version"]) == (0.1, "test-v1")

            # Verify load_universe.store_universe rotates Redis CACHE_GENERATION_KEY cleanly.
            gen_before = client.app.state.redis.get(CACHE_GENERATION_KEY)
            bootstrap = load_bootstrap_model(settings.model_path)
            store_universe(
                database,
                Universe(
                    companies={"AAA": "HOSE"},
                    features={("AAA", 2026): {"leverage": 0.3, "liquidity": 1.0, "total_assets": 110.0}},
                    scores={("AAA", 2026): 0.2},
                ),
                bootstrap,
                redis_url=settings.redis_url,
            )
            gen_after = client.app.state.redis.get(CACHE_GENERATION_KEY)
            assert isinstance(gen_after, str) and gen_after != gen_before and not gen_after.startswith("b'")
    finally:
        _clear_portfolio_cache(Redis.from_url(settings.redis_url, decode_responses=True))
        Base.metadata.drop_all(database, tables=tables)


def test_size_groups_match_companies_peers_across_exchange_switch_and_exclude_banks(seeded_settings, database, login):
    with TestClient(create_app(seeded_settings)) as client:
        _clear_portfolio_cache(client.app.state.redis)
        try:
            with client.app.state.session_factory.begin() as session:
                items = [
                    ("A1", "HOSE", 100, "HNX", "non_financial", 0.2),
                    ("A2", "HNX", 200, "HNX", "non_financial", 0.3),
                    ("A3", "HNX", 300, "HNX", "non_financial", 0.8),
                    ("BK1", "HNX", 50_000, "HNX", "bank", 0.9),
                ]
                for ticker, reg_ex, assets, rep_ex, etype, sc in items:
                    comp = Company(ticker=ticker, exchange=reg_ex, name=ticker)
                    session.add(comp)
                    session.flush()
                    session.add(FinancialFeature(
                        company_id=comp.id, fiscal_year=2025,
                        feature_data=json.dumps({
                            "total_assets": assets,
                            "reported_financials": {"exchange": rep_ex, "entity_type": etype},
                        }),
                    ))
                    session.add(Score(
                        company_id=comp.id, fiscal_year=2025, score=sc, threshold=0.5,
                        prediction=sc >= 0.5, model_version="test-v1", run_purpose="production",
                        scored_at=datetime(2026, 1, 1),
                    ))
            viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}
            dist = client.get(f"{PORTFOLIO}/distribution?year=2025&group_by=size_bucket", headers=viewer).json()
            assert [row["group"] for row in dist["groups"]] == ["small", "medium", "large", None]
            buckets = {row["group"]: row["total_companies"] for row in dist["groups"]}
            # A1(100, p=0->small), A2(200, p=50->medium), A3(300, p=100->large); BK1 is bank -> None bucket in size_bucket!
            assert buckets == {"small": 1, "medium": 1, "large": 1, None: 1}
            for ticker, expected_group in (("A1", "small"), ("A2", "medium"), ("A3", "large")):
                peer_resp = client.get(f"/api/v1/companies/{ticker}/peers?year=2025", headers=viewer).json()
                assert peer_resp["exchange"] == "HNX"
                assert peer_resp["size_group"] == expected_group
        finally:
            _clear_portfolio_cache(client.app.state.redis)
