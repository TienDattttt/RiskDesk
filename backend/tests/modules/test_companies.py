import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.modules.companies.models import Company, FinancialFeature
from app.modules.scores.models import Score


COMPANIES = "/api/v1/companies"


@pytest.fixture
def client(seeded_settings):
    with TestClient(create_app(seeded_settings)) as client:
        with client.app.state.session_factory.begin() as session:
            names = ["AAB", "AAA", "AAC", "AAD", "AAE"] + [f"BIG{i:02}" for i in range(11)]
            companies = [
                Company(ticker=ticker, exchange="HOSE", name="Công ty Ánh Dương" if ticker == "AAA" else ticker)
                for ticker in names
            ]
            other_exchange = Company(ticker="XAA", exchange="HNX", name="XAA")
            unscored = Company(ticker="EMPTY", exchange="HOSE", name="Empty 100%")
            session.add_all([*companies, other_exchange, unscored])
            session.flush()
            company = companies[1]
            for index, peer in enumerate(companies):
                industry = "Energy" if index == 4 else "Materials"
                session.add(FinancialFeature(
                    company_id=peer.id, fiscal_year=2025,
                    feature_data=json.dumps({
                        "industry": industry, "total_assets": 100 + index * 100,
                        "debt_to_assets": [0.2, 0.5, 0.4, 0.6][index % 4],
                    }),
                ))
            session.add(FinancialFeature(
                company_id=other_exchange.id, fiscal_year=2025,
                feature_data='{"industry":"Materials","total_assets":210,"debt_to_assets":0.99}',
            ))
            session.add(FinancialFeature(
                company_id=unscored.id, fiscal_year=2025, feature_data='{"debt_to_assets":0.9}',
            ))
            session.add(FinancialFeature(
                company_id=company.id, fiscal_year=2023, feature_data='{"debt_to_assets":0.35}',
            ))
            session.add(FinancialFeature(
                company_id=company.id, fiscal_year=2024, feature_data='{"total_assets":190}',
            ))
            for peer, year, score, threshold, version in [
                (company, 2020, 0.7, 0.6, "legacy"),
                (company, 2023, 0.3, 0.5, "test-v1"),
                (company, 2025, 0.9, 0.4, "v1"),
                (company, 2025, 0.65, 0.65, "test-v1"),
                (companies[0], 2025, 0.2, 0.65, "test-v1"),
                (companies[2], 2025, 0.65, 0.65, "test-v1"),
                (companies[3], 2025, 0.8, 0.65, "test-v1"),
                (companies[4], 2025, 0.9, 0.65, "test-v1"),
                (other_exchange, 2025, 0.1, 0.5, "v1"),
            ]:
                breakdown = (
                    '{"feature_contributions":[{"feature":"roa","contribution":0.1},'
                    '{"feature":"debt_to_assets","contribution":-0.8}]}'
                    if peer is company and year == 2025 and version == "test-v1" else None
                )
                if peer is company and year == 2023:
                    breakdown = json.dumps({
                        "score": score, "prediction": 0, "threshold_used": threshold,
                        "model_version": version, "feature_contributions": None,
                    })
                session.add(Score(
                    company_id=peer.id, fiscal_year=year, score=score, prediction=score >= threshold,
                    threshold=threshold, model_version=version, breakdown=breakdown,
                    scored_at=datetime(2026, 1, 2 if version == "v2" else 1),
                ))
        yield client


@pytest.fixture
def viewer(client, login):
    return {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}


def test_company_list_filters_pages_and_escapes_search(client, viewer):
    response = client.get(COMPANIES, headers=viewer, params={"exchange": "hose", "search": "aa", "page": 2, "page_size": 2})
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "ticker": "AAC",
                "name": "AAC",
                "exchange": "HOSE",
                "latest_year": 2025,
                "latest_score": 0.65,
                "previous_score": None,
                "score_delta": None,
                "risk_level": "high",
                "entity_type": None,
                "recent_scores": [{"year": 2025, "score": 0.65}],
            },
            {
                "ticker": "AAD",
                "name": "AAD",
                "exchange": "HOSE",
                "latest_year": 2025,
                "latest_score": 0.8,
                "previous_score": None,
                "score_delta": None,
                "risk_level": "high",
                "entity_type": None,
                "recent_scores": [{"year": 2025, "score": 0.8}],
            },
        ],
        "page": 2, "page_size": 2, "total": 5,
    }
    for search, ticker in [("ánh dương", "AAA"), ("%", "EMPTY")]:
        result = client.get(COMPANIES, headers=viewer, params={"search": search}).json()
        assert [company["ticker"] for company in result["items"]] == [ticker]


def test_profile_shows_latest_score_and_comparable_universe_percentile(client, viewer):
    response = client.get(f"{COMPANIES}/aaa", headers=viewer)
    assert response.status_code == 200
    assert response.json() == {
        "ticker": "AAA", "name": "Công ty Ánh Dương", "exchange": "HOSE", "fiscal_year": 2025,
        "score": 0.65, "prediction": 1, "risk_level": "high", "threshold": 0.65,
        "model_version": "test-v1", "percentile": 37.5,
    }
    unscored = client.get(f"{COMPANIES}/EMPTY", headers=viewer)
    assert unscored.status_code == 200
    assert unscored.json()["score"] is None and unscored.json()["percentile"] is None


def test_company_not_found(client, viewer):
    response = client.get(f"{COMPANIES}/MISSING", headers=viewer)
    assert response.status_code == 404
    assert "MISSING" in response.json()["detail"]


def test_history_has_one_auditable_score_per_fiscal_year(client, viewer):
    response = client.get(f"{COMPANIES}/AAA/score-history?years=5", headers=viewer)
    assert response.status_code == 200
    assert [
        (point["fiscal_year"], point["model_version"], point["threshold"], point["risk_level"])
        for point in response.json()["items"]
    ] == [(2023, "test-v1", 0.5, "medium"), (2025, "test-v1", 0.65, "high")]


def test_breakdown_uses_latest_year_and_sorts_by_absolute_contribution(client, viewer):
    response = client.get(f"{COMPANIES}/AAA/score-breakdown", headers=viewer)
    assert response.status_code == 200
    result = response.json()
    assert (result["fiscal_year"], result["model_version"], result["threshold"]) == (2025, "test-v1", 0.65)
    assert result["contributions"] == [
        {"feature": "debt_to_assets", "contribution": -0.8},
        {"feature": "roa", "contribution": 0.1},
    ]


def test_missing_year_score_has_clear_detail(client, viewer):
    response = client.get(f"{COMPANIES}/AAA/score-breakdown?year=2024", headers=viewer)
    assert response.status_code == 404
    assert "score" in response.json()["detail"].lower()
    assert "AAA" in response.json()["detail"] and "2024" in response.json()["detail"]


def test_breakdown_does_not_turn_score_metadata_into_contributions(client, viewer):
    response = client.get(f"{COMPANIES}/AAA/score-breakdown?year=2023", headers=viewer)
    assert response.status_code == 200
    assert response.json()["contributions"] == []


def test_financial_trend_returns_values_and_preserves_missing_ratios(client, viewer):
    response = client.get(f"{COMPANIES}/AAA/financial-trend?metric=debt_to_assets&years=3", headers=viewer)
    assert response.status_code == 200
    assert response.json()["items"] == [
        {"fiscal_year": 2023, "value": 0.35},
        {"fiscal_year": 2024, "value": None},
        {"fiscal_year": 2025, "value": 0.5},
    ]


def test_peers_match_exchange_and_size_and_report_separate_industry_benchmark(client, viewer):
    response = client.get(f"{COMPANIES}/AAA/peers", headers=viewer)
    assert response.status_code == 200
    result = response.json()
    assert result["fiscal_year"] == 2025
    assert result["peer_count"] == 4
    assert [peer["ticker"] for peer in result["peers"]] == ["AAB", "AAC", "AAD", "AAE"]
    assert result["industry"] == "Materials"
    metric = result["metrics"]["debt_to_assets"]
    assert metric["peer_average"] == pytest.approx(0.35)
    assert metric["industry_average"] == pytest.approx(6.1 / 14)
    assert metric["percentile"] == pytest.approx(75)
    assert result["score"]["model_version"] == "test-v1"
    assert result["score"]["peer_count"] == 4
    assert result["score"]["industry_average"] == pytest.approx(0.55)


def test_peer_exchange_and_unscored_ratios_follow_the_selected_report(client, viewer):
    with client.app.state.session_factory.begin() as session:
        company_report = session.scalar(
            select(FinancialFeature).join(Company).where(Company.ticker == "AAA", FinancialFeature.fiscal_year == 2024),
        )
        company_report.feature_data = json.dumps({
            "total_assets": 190, "reported_financials": {"exchange": "HNX"}, "reported_ratios": {"current_ratio": 1.3},
        })
        peer = session.scalar(select(Company).where(Company.ticker == "XAA"))
        session.add(FinancialFeature(company_id=peer.id, fiscal_year=2024, feature_data=json.dumps({
            "total_assets": 190, "reported_ratios": {"current_ratio": 0.8},
        })))
    comparison = client.get(f"{COMPANIES}/AAA/peers?year=2024", headers=viewer).json()
    assert comparison["exchange"] == "HNX"
    assert [peer["ticker"] for peer in comparison["peers"]] == ["XAA"]
    assert comparison["metrics"]["current_ratio"]["peer_average"] == 0.8
    trend = client.get(f"{COMPANIES}/AAA/financial-trend?metric=current_ratio&years=3", headers=viewer).json()
    assert {"fiscal_year": 2024, "value": 1.3} in trend["items"]


def test_peers_do_not_claim_industry_average_with_missing_metadata(client, viewer):
    response = client.get(f"{COMPANIES}/EMPTY/peers?year=2025", headers=viewer)
    assert response.status_code == 200
    result = response.json()
    assert result["size_group"] is None and result["industry"] is None
    assert result["peer_count"] == 0
    assert result["metrics"]["debt_to_assets"]["industry_average"] is None


@pytest.mark.parametrize("path", ["", "/AAA", "/AAA/score-history", "/AAA/score-breakdown",
                                  "/AAA/financial-trend?metric=roa", "/AAA/peers"])
def test_all_company_routes_require_access_token(client, path):
    assert client.get(COMPANIES + path).status_code == 401


def test_peers_exclude_banks_and_compute_robust_medians(seeded_settings, login):
    with TestClient(create_app(seeded_settings)) as client:
        with client.app.state.session_factory.begin() as session:
            tickers = ("SUBJ", "PEER1", "PEER2", "OUTLIER", *(f"BIG{i}" for i in range(7)), "MEGA_BANK")
            companies = {ticker: Company(ticker=ticker, exchange="HOSE", name=ticker) for ticker in tickers}
            session.add_all(companies.values())
            session.flush()
            rows = [
                ("SUBJ", 100, "Energy", 0.08),
                ("PEER1", 101, "Energy", 0.10),
                ("PEER2", 102, "Energy", 0.14),
                ("OUTLIER", 103, "Energy", 814.25),
                *((f"BIG{i}", 500 + i * 100, "Retail", 0.05) for i in range(7)),
            ]
            for ticker, assets, industry, margin in rows:
                session.add(FinancialFeature(
                    company_id=companies[ticker].id, fiscal_year=2025,
                    feature_data=json.dumps({
                        "total_assets": assets, "industry": industry, "net_margin": margin,
                        "reported_financials": {"entity_type": "non_financial", "exchange": "HOSE"},
                    }),
                ))
            session.add(FinancialFeature(
                company_id=companies["MEGA_BANK"].id, fiscal_year=2025,
                feature_data=json.dumps({
                    "total_assets": 100_000, "industry": "Banking", "net_margin": 0.45,
                    "reported_financials": {"entity_type": "bank", "exchange": "HOSE"},
                }),
            ))

        viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}
        subj = client.get(f"{COMPANIES}/SUBJ/peers?year=2025", headers=viewer)
        assert subj.status_code == 200, subj.text
        data = subj.json()
        assert "MEGA_BANK" not in [peer["ticker"] for peer in data["peers"]]
        assert data["size_group"] == "small"
        assert data["peer_count"] == 3
        margin_metric = data["metrics"]["net_margin"]
        assert margin_metric["peer_median"] == pytest.approx(0.14)
        assert margin_metric["industry_median"] == pytest.approx(0.14)
        assert margin_metric["peer_average"] > 200

        bank = client.get(f"{COMPANIES}/MEGA_BANK/peers?year=2025", headers=viewer)
        assert bank.status_code == 200, bank.text
        assert bank.json()["peer_count"] == 0 and bank.json()["size_group"] is None


def test_score_breakdown_reproduces_legacy_contributions_on_the_fly(seeded_settings, login):
    from app.modules.inference.service import ScoringService

    with TestClient(create_app(seeded_settings)) as client:
        scored = ScoringService(client.app.state.model).score_single({"leverage": 0.8, "liquidity": -0.1})
        with client.app.state.session_factory.begin() as session:
            comp = Company(ticker="REPRO", exchange="HOSE", name="Repro")
            session.add(comp)
            session.flush()
            session.add(FinancialFeature(
                company_id=comp.id, fiscal_year=2025,
                feature_data='{"leverage":0.8,"liquidity":-0.1,"total_assets":100}',
            ))
            session.add(Score(
                company_id=comp.id, fiscal_year=2025, score=scored.score,
                prediction=bool(scored.prediction), threshold=scored.threshold_used,
                model_version="test-v1", run_purpose="production", breakdown=None,
                scored_at=datetime(2026, 1, 1),
            ))
        viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}
        resp = client.get(f"{COMPANIES}/REPRO/score-breakdown", headers=viewer)
        assert resp.status_code == 200, resp.text
        assert resp.json()["contributions"] == sorted(
            [c.model_dump() for c in (scored.feature_contributions or [])],
            key=lambda item: (-abs(item["contribution"]), item["feature"]),
        )


def test_profile_supports_historical_year_percentile(client, viewer):
    with client.app.state.session_factory.begin() as session:
        peers = {
            row.ticker: row
            for row in session.scalars(select(Company).where(Company.ticker.in_(("AAB", "AAC", "AAD"))))
        }
        for ticker, score in (("AAB", 0.1), ("AAC", 0.5), ("AAD", 0.9)):
            session.add(Score(
                company_id=peers[ticker].id,
                fiscal_year=2023,
                score=score,
                prediction=score >= 0.5,
                threshold=0.5,
                model_version="test-v1",
                run_purpose="production",
                scored_at=datetime(2026, 1, 1),
            ))

    hist = client.get(f"{COMPANIES}/AAA?year=2023", headers=viewer)
    assert hist.status_code == 200, hist.text
    body = hist.json()
    assert body["fiscal_year"] == 2023
    assert body["score"] == 0.3
    assert body["percentile"] == pytest.approx(100 / 3)

    latest = client.get(f"{COMPANIES}/AAA", headers=viewer)
    assert latest.status_code == 200
    assert latest.json()["fiscal_year"] == 2025
    assert latest.json()["percentile"] == 37.5

    unscored_year = client.get(f"{COMPANIES}/AAA?year=2024", headers=viewer)
    assert unscored_year.status_code == 200
    assert unscored_year.json()["score"] is None
    assert unscored_year.json()["percentile"] is None

    assert client.get(f"{COMPANIES}/AAA?year=1989", headers=viewer).status_code == 422
    assert client.get(f"{COMPANIES}/AAA?year=2101", headers=viewer).status_code == 422


def test_directory_aligns_exchange_with_fiscal_exchange_for_scored_year(client, viewer):
    with client.app.state.session_factory.begin() as session:
        feat = session.scalar(
            select(FinancialFeature).join(Company).where(Company.ticker == "AAA", FinancialFeature.fiscal_year == 2025)
        )
        payload = json.loads(feat.feature_data)
        payload["reported_financials"] = {"exchange": "HNX"}
        feat.feature_data = json.dumps(payload)

    hnx_res = client.get(COMPANIES, headers=viewer, params={"exchange": "HNX", "search": "AAA"})
    assert hnx_res.status_code == 200, hnx_res.text
    assert hnx_res.json()["total"] == 1
    assert hnx_res.json()["items"][0]["ticker"] == "AAA"
    assert hnx_res.json()["items"][0]["exchange"] == "HNX"

    hose_res = client.get(COMPANIES, headers=viewer, params={"exchange": "HOSE", "search": "AAA"})
    assert hose_res.status_code == 200, hose_res.text
    assert hose_res.json()["total"] == 0
    assert hose_res.json()["items"] == []

    # Empty page > 1 exercises count_query with exchange filter on fiscal_exchange()
    page_res = client.get(COMPANIES, headers=viewer, params={"exchange": "HNX", "page": 10, "page_size": 20})
    assert page_res.status_code == 200, page_res.text
    assert page_res.json()["total"] == 2
