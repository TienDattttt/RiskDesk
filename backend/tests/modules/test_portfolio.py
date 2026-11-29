import json
from datetime import datetime
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError
from sqlalchemy import select

from app.main import create_app
from app.modules.companies.models import Company, FinancialFeature
from app.modules.scores.models import Score


PORTFOLIO = "/api/v1/portfolio"


@pytest.fixture
def portfolio(seeded_settings, login):
    with TestClient(create_app(seeded_settings)) as client:
        cache = {}
        client.app.state.redis.get = Mock(side_effect=cache.get)
        client.app.state.redis.setex = Mock(side_effect=lambda key, ttl, value: cache.update({key: value}))
        with client.app.state.session_factory.begin() as session:
            companies = {
                ticker: Company(ticker=ticker, name=ticker, exchange=exchange)
                for ticker, exchange in [("AAA", "HOSE"), ("BBB", "HOSE"), ("CCC", "HOSE"),
                                         ("DDD", "HNX"), ("EEE", "HNX"), ("FFF", "HOSE")]
            }
            session.add_all(companies.values())
            session.flush()
            for ticker, year, values in [
                ("AAA", 2025, {"total_assets": 100, "industry": "  Energy  "}),
                ("BBB", 2025, {"total_assets": "200", "industry": "Energy"}),
                ("CCC", 2025, {"total_assets": 200}),
                ("DDD", 2025, {"total_assets": 20, "industry": "   "}),
                ("EEE", 2025, {"total_assets": "missing"}),
                ("FFF", 2025, {"total_assets": 400}),
                ("AAA", 2024, {"total_assets": 80}),
            ]:
                session.add(FinancialFeature(
                    company_id=companies[ticker].id, fiscal_year=year, feature_data=json.dumps(values),
                ))
            for ticker, year, score, version in [
                ("AAA", 2022, 0.4, "v1"),
                ("AAA", 2024, 0.125, "v1"), ("BBB", 2024, 0.625, "v1"), ("CCC", 2024, 0.25, "v2"),
                ("DDD", 2024, 0.125, "v1"),
                ("AAA", 2025, 0.875, "v1"), ("AAA", 2025, 0.625, "v2"), ("BBB", 2025, 0.25, "v2"),
                ("CCC", 2025, 0.625, "v2"), ("DDD", 2025, 0.625, "v2"), ("EEE", 2025, 0.125, "v2"),
            ]:
                session.add(Score(
                    company_id=companies[ticker].id, fiscal_year=year, score=score, threshold=0.5,
                    prediction=score >= 0.5, model_version=version, scored_at=datetime(2026, 1, 1),
                ))
        viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}
        yield client, viewer


def test_summary_uses_latest_score_per_company_year_and_caches(portfolio):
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
    assert client.get(f"{PORTFOLIO}/summary", headers=viewer).json() == result
    cache = client.app.state.redis.setex
    assert cache.call_count == 1
    assert cache.call_args.args[1] == 300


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


def test_movers_compare_consecutive_years_rank_ties_and_respect_direction(portfolio):
    client, viewer = portfolio
    response = client.get(f"{PORTFOLIO}/movers?year=2025&direction=worse&limit=2", headers=viewer)
    assert response.status_code == 200, response.text
    moves = response.json()["items"]
    assert [(item["ticker"], item["delta"]) for item in moves] == [("AAA", 0.5), ("DDD", 0.5)]
    assert (moves[0]["model_version"], moves[0]["previous_model_version"]) == ("v2", "v1")
    better = client.get(f"{PORTFOLIO}/movers?direction=better", headers=viewer).json()["items"]
    assert [(item["ticker"], item["delta"]) for item in better] == [("BBB", -0.375)]
    assert client.get(f"{PORTFOLIO}/movers?year=2024", headers=viewer).json()["items"] == []
    comparable = client.get(f"{PORTFOLIO}/movers?year=2025&same_basis=true", headers=viewer).json()["items"]
    assert [(item["ticker"], item["risk_level"]) for item in comparable] == [("CCC", "high")]


def test_same_basis_movers_use_one_method_in_both_directions(portfolio):
    client, viewer = portfolio
    with client.app.state.session_factory.begin() as session:
        other_method = session.scalars(select(Score).join(Company).where(Company.ticker == "BBB"))
        for point in other_method:
            point.model_version = "v3"
        prior = session.scalar(select(Score).join(Company).where(Company.ticker == "DDD", Score.fiscal_year == 2024))
        prior.model_version = "v2"
    endpoint = f"{PORTFOLIO}/movers?year=2025&same_basis=true"
    worse = client.get(endpoint + "&direction=worse", headers=viewer).json()["items"]
    assert [item["ticker"] for item in worse] == ["DDD", "CCC"]
    assert client.get(endpoint + "&direction=better", headers=viewer).json()["items"] == []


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
    assert {group["group"]: group["total_companies"] for group in fallback["groups"]} == {"medium": 1, None: 3}


def test_token_required_and_cache_failure_uses_sql(portfolio):
    client, viewer = portfolio
    for path in ("summary", "distribution", "movers", "trend", "sector-heatmap"):
        assert client.get(f"{PORTFOLIO}/{path}").status_code == 401
    client.app.state.redis.get = Mock(side_effect=ConnectionError)
    response = client.get(f"{PORTFOLIO}/summary?year=2022", headers=viewer)
    assert response.status_code == 200, response.text
    assert response.json()["total_companies"] == 1
    assert response.json()["delta"] is None
