import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import mssql

from app.main import create_app
from app.modules.companies.models import Company, FinancialFeature
from app.modules.scores.models import Score
from app.modules.screening.models import ScreeningView
from app.modules.screening.schemas import (
    RankingPage,
    ScorePoint,
    ScreeningCompany,
    ScreeningSummary,
)
from app.modules.screening.service import (
    _build_company_item,
    _recent_scores_query,
    _sort,
    _summary_query,
    _universe,
)


def test_b5_schemas_and_openapi_expose_history_and_summary_fields():
    summary = ScreeningSummary(low=10, medium=5, high=3, unscored=2)
    company = ScreeningCompany(
        ticker="FPT",
        name="FPT Corp",
        exchange="HOSE",
        fiscal_year=2025,
        model_version="v1",
        score=0.15,
        features={"roa": 0.12},
        previous_score=0.10,
        score_delta=0.05,
        recent_scores=[ScorePoint(year=2024, score=0.10), ScorePoint(year=2025, score=0.15)],
    )
    page = RankingPage(items=[company], page=1, page_size=20, total=20, summary=summary)
    dumped = page.model_dump()
    assert dumped["summary"] == {"low": 10, "medium": 5, "high": 3, "unscored": 2}
    assert dumped["items"][0]["previous_score"] == 0.10
    assert dumped["items"][0]["score_delta"] == 0.05
    assert dumped["items"][0]["recent_scores"] == [{"year": 2024, "score": 0.10}, {"year": 2025, "score": 0.15}]

    # Defaults remain backward-compatible when fields are omitted
    minimal = ScreeningCompany(
        ticker="VNM", name="Vinamilk", exchange="HOSE", fiscal_year=2025, model_version="v1", score=None, features={},
    )
    assert minimal.previous_score is None
    assert minimal.score_delta is None
    assert minimal.recent_scores == []
    assert RankingPage(items=[], page=1, page_size=20, total=0).summary is None

    spec = create_app().openapi()
    schemas = spec["components"]["schemas"]
    assert "ScreeningSummary" in schemas
    assert "previous_score" in schemas["ScreeningCompany"]["properties"]
    assert "score_delta" in schemas["ScreeningCompany"]["properties"]
    assert "recent_scores" in schemas["ScreeningCompany"]["properties"]
    score_point_ref = schemas["ScreeningCompany"]["properties"]["recent_scores"]["items"]["$ref"].split("/")[-1]
    assert score_point_ref in schemas
    assert set(schemas[score_point_ref]["properties"]) == {"year", "score"}
    assert "summary" in schemas["RankingPage"]["properties"]


def test_build_company_item_computes_yoy_delta_only_for_consecutive_year():
    recent = [
        ScorePoint(year=2021, score=0.12),
        ScorePoint(year=2022, score=0.14),
        ScorePoint(year=2023, score=0.16),
        ScorePoint(year=2024, score=0.20),
        ScorePoint(year=2025, score=0.35),
    ]
    item = _build_company_item(
        ticker="HPG",
        name="Hoa Phat",
        exchange="HOSE",
        year=2025,
        model_version="v1",
        score=0.35,
        features={"debt_to_assets": 0.55},
        recent_scores=recent,
    )
    assert item.previous_score == 0.20
    assert item.score_delta == pytest.approx(0.15)
    assert len(item.recent_scores) == 5

    # Missing year - 1 (2024 absent) yields None for previous_score and score_delta
    gap_item = _build_company_item(
        ticker="GAP",
        name="Gap Co",
        exchange="HNX",
        year=2025,
        model_version="v1",
        score=0.35,
        features={},
        recent_scores=[ScorePoint(year=2023, score=0.18), ScorePoint(year=2025, score=0.35)],
    )
    assert gap_item.previous_score is None
    assert gap_item.score_delta is None

    # Unscored current year yields None for score_delta even when previous_score exists
    unscored_item = _build_company_item(
        ticker="UNS",
        name="Unscored Co",
        exchange="HOSE",
        year=2025,
        model_version="v1",
        score=None,
        features={},
        recent_scores=[ScorePoint(year=2024, score=0.22)],
    )
    assert unscored_item.previous_score == 0.22
    assert unscored_item.score_delta is None


def test_b5_mssql_cte_and_summary_queries_compile_without_in_lists():
    model = SimpleNamespace(model_version="test-v1", feature_names=("roa", "debt_to_assets"), threshold=0.2)
    universe = _universe(2025, model, "HOSE")

    summary_sql = str(_summary_query(universe).compile(dialect=mssql.dialect()))
    assert "AS unscored" in summary_sql
    assert "AS high" in summary_sql
    assert "AS medium" in summary_sql
    assert "AS low" in summary_sql

    paged = _sort(universe, Score.score, "desc").offset(20).limit(20)
    ranking_targets = paged.with_only_columns(Company.id.label("company_id"), maintain_column_froms=True)
    ranking_history_sql = str(_recent_scores_query(ranking_targets, 2025, "test-v1").compile(dialect=mssql.dialect()))
    assert "WITH screening_targets AS" in ranking_history_sql
    assert "screening_recent_scores AS" in ranking_history_sql
    assert "row_number() OVER (PARTITION BY scores.company_id, scores.fiscal_year" in ranking_history_sql
    assert "scores.company_id IN (" not in ranking_history_sql

    filter_targets = universe.with_only_columns(Company.id.label("company_id"), maintain_column_froms=True)
    filter_history_sql = str(_recent_scores_query(filter_targets, 2025, "test-v1").compile(dialect=mssql.dialect()))
    assert "WITH screening_targets AS" in filter_history_sql
    assert "scores.company_id IN (" not in filter_history_sql


@pytest.fixture
def b5_client(database, seeded_settings):
    ScreeningView.__table__.create(database)
    try:
        with TestClient(create_app(seeded_settings)) as client:
            with client.app.state.session_factory.begin() as session:
                companies = {
                    ticker: Company(ticker=ticker, name=f"Company {ticker}", exchange=exchange)
                    for ticker, exchange in [
                        ("H01", "HOSE"),
                        ("H02", "HOSE"),
                        ("H03", "HOSE"),
                        ("H04", "HOSE"),
                        ("N01", "HNX"),
                    ]
                }
                session.add_all(companies.values())
                session.flush()

                # H01: 6 consecutive years (2020..2025) to verify 5-year window cap (2021..2025) & high risk
                for yr, sc in [(2020, 0.1), (2021, 0.2), (2022, 0.3), (2023, 0.4), (2024, 0.6), (2025, 0.85)]:
                    session.add(Score(
                        company_id=companies["H01"].id, fiscal_year=yr, model_version="test-v1",
                        threshold=0.7, score=sc, prediction=sc >= 0.7, run_purpose="production",
                    ))
                # Shadow score & retired model score should be ignored in history
                session.add(Score(
                    company_id=companies["H01"].id, fiscal_year=2024, model_version="retired-v0",
                    threshold=0.7, score=0.99, prediction=True, run_purpose="production",
                ))
                session.add(FinancialFeature(
                    company_id=companies["H01"].id, fiscal_year=2025,
                    feature_data=json.dumps({"leverage": 0.8, "liquidity": 0.2}),
                ))

                # H02: medium risk in 2025 (0.5), missing 2024 (only 2023 = 0.2)
                for yr, sc in [(2023, 0.2), (2025, 0.5)]:
                    session.add(Score(
                        company_id=companies["H02"].id, fiscal_year=yr, model_version="test-v1",
                        threshold=0.7, score=sc, prediction=False, run_purpose="production",
                    ))
                session.add(FinancialFeature(
                    company_id=companies["H02"].id, fiscal_year=2025,
                    feature_data=json.dumps({"leverage": 0.5, "liquidity": 0.5}),
                ))

                # H03: low risk in 2025 (0.2), previous 2024 = 0.3 (improved -0.1)
                for yr, sc in [(2024, 0.3), (2025, 0.2)]:
                    session.add(Score(
                        company_id=companies["H03"].id, fiscal_year=yr, model_version="test-v1",
                        threshold=0.7, score=sc, prediction=False, run_purpose="production",
                    ))
                session.add(FinancialFeature(
                    company_id=companies["H03"].id, fiscal_year=2025,
                    feature_data=json.dumps({"leverage": 0.3, "liquidity": 1.2}),
                ))

                # H04: unscored in 2025 (only FinancialFeature), scored in 2024 (0.4)
                session.add(Score(
                    company_id=companies["H04"].id, fiscal_year=2024, model_version="test-v1",
                    threshold=0.7, score=0.4, prediction=False, run_purpose="production",
                ))
                session.add(FinancialFeature(
                    company_id=companies["H04"].id, fiscal_year=2025,
                    feature_data=json.dumps({"leverage": 0.9, "liquidity": -0.2}),
                ))

                # N01: HNX high risk in 2025 (0.9), 2024 (0.75)
                for yr, sc in [(2024, 0.75), (2025, 0.9)]:
                    session.add(Score(
                        company_id=companies["N01"].id, fiscal_year=yr, model_version="test-v1",
                        threshold=0.7, score=sc, prediction=True, run_purpose="production",
                    ))
                session.add(FinancialFeature(
                    company_id=companies["N01"].id, fiscal_year=2025,
                    feature_data=json.dumps({"leverage": 0.85, "liquidity": -0.1}),
                ))
            yield client
    finally:
        ScreeningView.__table__.drop(database)


def test_b5_ranking_returns_full_universe_summary_and_five_year_history(b5_client, login):
    headers = {"Authorization": f"Bearer {login(b5_client, 'analyst')['access_token']}"}
    page1 = b5_client.get("/api/v1/screening/ranking?year=2025&page=1&page_size=2", headers=headers)
    assert page1.status_code == 200, page1.text
    body = page1.json()
    assert body["total"] == 5
    # Full universe across all 5 companies (not just page_size=2): high=2 (N01, H01), medium=1 (H02), low=1 (H03), unscored=1 (H04)
    assert body["summary"] == {"low": 1, "medium": 1, "high": 2, "unscored": 1}
    assert [item["ticker"] for item in body["items"]] == ["N01", "H01"]

    h01 = body["items"][1]
    assert h01["previous_score"] == pytest.approx(0.6)
    assert h01["score_delta"] == pytest.approx(0.25)
    assert [pt["year"] for pt in h01["recent_scores"]] == [2021, 2022, 2023, 2024, 2025]

    # Exchange filter updates summary to HOSE-only universe
    hose = b5_client.get("/api/v1/screening/ranking?year=2025&exchange=HOSE&page=1&page_size=2", headers=headers).json()
    assert hose["total"] == 4
    assert hose["summary"] == {"low": 1, "medium": 1, "high": 1, "unscored": 1}
    assert [item["ticker"] for item in hose["items"]] == ["H01", "H02"]

    # Page 2 of all-universe ranking exposes H02 (missing 2024) and H03 (improved YoY)
    page2 = b5_client.get("/api/v1/screening/ranking?year=2025&page=2&page_size=2", headers=headers).json()
    by_ticker = {item["ticker"]: item for item in page2["items"]}
    assert by_ticker["H02"]["previous_score"] is None
    assert by_ticker["H02"]["score_delta"] is None
    assert [pt["year"] for pt in by_ticker["H02"]["recent_scores"]] == [2023, 2025]
    assert by_ticker["H03"]["previous_score"] == pytest.approx(0.3)
    assert by_ticker["H03"]["score_delta"] == pytest.approx(-0.1)


def test_b5_filter_populates_recent_scores_and_delta(b5_client, login):
    headers = {"Authorization": f"Bearer {login(b5_client, 'analyst')['access_token']}"}
    resp = b5_client.post(
        "/api/v1/screening/filter",
        headers=headers,
        json={"year": 2025, "logic": "AND", "conditions": {"leverage": {"operator": "gte", "value": 0.8}}},
    )
    assert resp.status_code == 200, resp.text
    items = {item["ticker"]: item for item in resp.json()}
    assert set(items) == {"N01", "H01", "H04"}
    assert items["N01"]["score_delta"] == pytest.approx(0.15)
    assert items["H04"]["score"] is None
    assert items["H04"]["previous_score"] == pytest.approx(0.4)
    assert items["H04"]["score_delta"] is None
