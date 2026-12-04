import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import mssql

from app.main import create_app
from app.modules.companies import router as companies_router
from app.modules.companies.models import Company, FinancialFeature
from app.modules.companies.schemas import (
    CompanyDirectoryItem,
    CompanyList,
    CompanySummary,
    PeerCompany,
    ScorePoint,
)
from app.modules.companies.service import CompanyService
from app.modules.scores.models import Score


COMPANIES = "/api/v1/companies"


class _MappingsResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return list(self._rows)


class _ScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one(self):
        return self._value


class _SpySession:
    def __init__(self, execute_responses):
        self._responses = list(execute_responses)
        self.statements = []
        self.scalar_statements = []

    def execute(self, statement):
        self.statements.append(statement)
        return self._responses.pop(0)

    def scalar(self, statement):
        self.scalar_statements.append(statement)
        return None


def test_company_summary_remains_unchanged_and_directory_item_extends_it():
    assert set(CompanySummary.model_fields) == {"ticker", "name", "exchange"}
    assert issubclass(CompanyDirectoryItem, CompanySummary)

    item = CompanyDirectoryItem(
        ticker="FPT",
        name="FPT Corp",
        exchange="HOSE",
        latest_year=2025,
        latest_score=0.12,
        previous_score=0.15,
        score_delta=-0.03,
        risk_level="low",
        entity_type="non_financial",
        recent_scores=[ScorePoint(year=2024, score=0.15), ScorePoint(year=2025, score=0.12)],
    )
    payload = CompanyList(items=[item], page=1, page_size=20, total=1).model_dump()
    assert payload["items"][0]["recent_scores"] == [
        {"year": 2024, "score": 0.15},
        {"year": 2025, "score": 0.12},
    ]

    peer = PeerCompany(ticker="CMG", name="CMC", exchange="HOSE", total_assets=500.0)
    assert peer.score is None
    assert peer.risk_level is None


def test_openapi_exposes_b4_directory_and_peer_contracts():
    spec = create_app().openapi()
    params = {param["name"]: param for param in spec["paths"][COMPANIES]["get"]["parameters"]}
    assert {"page", "page_size", "exchange", "search", "risk_level", "sort_by"} <= set(params)

    schemas = spec["components"]["schemas"]
    assert set(schemas["CompanySummary"]["properties"]) == {"ticker", "name", "exchange"}
    assert {
        "ticker",
        "name",
        "exchange",
        "latest_year",
        "latest_score",
        "previous_score",
        "score_delta",
        "risk_level",
        "entity_type",
        "recent_scores",
    } <= set(schemas["CompanyDirectoryItem"]["properties"])
    assert schemas["CompanyList"]["properties"]["items"]["items"]["$ref"].endswith("/CompanyDirectoryItem")
    assert {"score", "risk_level"} <= set(schemas["PeerCompany"]["properties"])


@pytest.mark.parametrize("risk_level", [None, "low", "medium", "high", "unscored"])
@pytest.mark.parametrize("sort_by", ["ticker", "score_desc", "score_asc", "delta_desc"])
def test_list_companies_compiles_single_cte_window_query_for_mssql(risk_level, sort_by):
    spy = _SpySession([
        _MappingsResult([
            {
                "ticker": "FPT",
                "name": "FPT Corp",
                "exchange": "HOSE",
                "latest_year": 2025,
                "latest_score": 0.25,
                "previous_score": 0.2,
                "score_delta": 0.05,
                "risk_level": "medium",
                "entity_type": "non_financial",
                "y2": 2024,
                "s2": 0.2,
                "y3": 2023,
                "s3": 0.18,
                "y4": 2022,
                "s4": 0.15,
                "y5": 2021,
                "s5": 0.12,
                "total_count": 1,
            }
        ])
    ])
    service = CompanyService(spy, model_version="v-test")
    result = service.list_companies(1, 20, "HOSE", "FP", risk_level=risk_level, sort_by=sort_by)

    assert len(spy.statements) == 1
    assert len(spy.scalar_statements) == 0
    compiled = str(spy.statements[0].compile(dialect=mssql.dialect()))
    lowered = compiled.lower()
    assert "with ranked_scores as" in lowered
    assert "score_summary as" in lowered
    assert "ranked_ff as" in lowered
    assert "latest_ff as" in lowered
    assert "row_number() over" in lowered
    assert "count(*) over () as total_count" in lowered
    assert "mssql_rn" in lowered or ("offset" in lowered and "fetch next" in lowered)

    assert result.total == 1
    assert len(result.items) == 1
    item = result.items[0]
    assert [point.year for point in item.recent_scores] == [2021, 2022, 2023, 2024, 2025]
    assert [point.score for point in item.recent_scores] == [0.12, 0.15, 0.18, 0.2, 0.25]
    assert item.score_delta == pytest.approx(0.05)


def test_list_companies_out_of_range_page_falls_back_to_count_query():
    spy = _SpySession([
        _MappingsResult([]),
        _ScalarResult(3),
    ])
    service = CompanyService(spy, model_version="v-test")
    result = service.list_companies(5, 20, None, None)

    assert len(spy.statements) == 2
    assert result.total == 3
    assert result.items == []


def test_peers_queries_peer_scores_even_when_subject_is_unscored():
    subj = SimpleNamespace(id=1, ticker="SUBJ", name="Subject", exchange="HOSE")
    peer_ok = SimpleNamespace(id=2, ticker="P1", name="Peer 1", exchange="HOSE")
    peer_high = SimpleNamespace(id=3, ticker="P2", name="Peer 2", exchange="HOSE")

    class _RowsResult:
        def __init__(self, rows):
            self._rows = rows

        def __iter__(self):
            return iter(self._rows)

        def all(self):
            return list(self._rows)

    spy = _SpySession([
        _RowsResult([
            (subj, json.dumps({"total_assets": 100, "reported_financials": {"entity_type": "non_financial"}}), "HOSE"),
            (peer_ok, json.dumps({"total_assets": 100, "reported_financials": {"entity_type": "non_financial"}}), "HOSE"),
            (peer_high, json.dumps({"total_assets": 100, "reported_financials": {"entity_type": "non_financial"}}), "HOSE"),
        ]),
        _RowsResult([
            (2, 0.15, 0.5),
            (3, 0.72, 0.5),
        ]),
    ])
    service = CompanyService(spy, model_version="v-prod")
    comparison = service._peers(subj, 2025)

    assert comparison is not None
    assert comparison.score is None
    assert len(spy.statements) == 2
    by_ticker = {peer.ticker: peer for peer in comparison.peers}
    assert by_ticker["P1"].score == pytest.approx(0.15)
    assert by_ticker["P1"].risk_level == "low"
    assert by_ticker["P2"].score == pytest.approx(0.72)
    assert by_ticker["P2"].risk_level == "high"


def test_router_list_companies_injects_active_production_version():
    fake_request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    fake_session = _SpySession([_MappingsResult([])])
    with patch.object(companies_router, "active_production_version_name", return_value="vn-bootstrap") as mock_version:
        service = companies_router.get_service(fake_request, fake_session)
    mock_version.assert_called_once_with(fake_request.app.state, fake_session)
    assert service.model_version == "vn-bootstrap"


def test_b4_directory_endpoint_filters_sorts_sparkline_and_entity_type(seeded_settings, login):
    with TestClient(create_app(seeded_settings)) as client:
        with client.app.state.session_factory.begin() as session:
            c_multi = Company(ticker="MULTI", exchange="HOSE", name="Multi Year Corp")
            c_gap = Company(ticker="GAP", exchange="HOSE", name="Gap Year Corp")
            c_bank = Company(ticker="BANK1", exchange="HNX", name="Bank Corp")
            session.add_all([c_multi, c_gap, c_bank])
            session.flush()

            session.add(FinancialFeature(
                company_id=c_multi.id,
                fiscal_year=2025,
                feature_data=json.dumps({"reported_financials": {"entity_type": "non_financial"}}),
            ))
            session.add(FinancialFeature(
                company_id=c_bank.id,
                fiscal_year=2025,
                feature_data=json.dumps({"reported_financials": {"entity_type": "bank"}}),
            ))
            for yr, sc in [(2020, 0.05), (2021, 0.10), (2022, 0.20), (2023, 0.30), (2024, 0.40), (2025, 0.75)]:
                session.add(Score(
                    company_id=c_multi.id,
                    fiscal_year=yr,
                    score=sc,
                    prediction=sc >= 0.7,
                    threshold=0.7,
                    model_version="test-v1",
                    run_purpose="production",
                    scored_at=datetime(2026, 1, 1),
                ))
            for yr, sc in [(2023, 0.60), (2025, 0.45)]:
                session.add(Score(
                    company_id=c_gap.id,
                    fiscal_year=yr,
                    score=sc,
                    prediction=False,
                    threshold=0.7,
                    model_version="test-v1",
                    run_purpose="production",
                    scored_at=datetime(2026, 1, 1),
                ))

        viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}
        resp = client.get(COMPANIES, headers=viewer, params={"sort_by": "score_desc"})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert [item["ticker"] for item in body["items"]] == ["MULTI", "GAP", "BANK1"]

        multi, gap, bank = body["items"]
        assert multi["latest_year"] == 2025
        assert multi["latest_score"] == pytest.approx(0.75)
        assert multi["previous_score"] == pytest.approx(0.40)
        assert multi["score_delta"] == pytest.approx(0.35)
        assert multi["risk_level"] == "high"
        assert multi["entity_type"] == "non_financial"
        assert multi["recent_scores"] == [
            {"year": 2021, "score": 0.10},
            {"year": 2022, "score": 0.20},
            {"year": 2023, "score": 0.30},
            {"year": 2024, "score": 0.40},
            {"year": 2025, "score": 0.75},
        ]

        assert gap["latest_year"] == 2025
        assert gap["previous_score"] is None
        assert gap["score_delta"] is None
        assert gap["risk_level"] == "medium"
        assert gap["recent_scores"] == [{"year": 2023, "score": 0.60}, {"year": 2025, "score": 0.45}]

        assert bank["latest_score"] is None
        assert bank["risk_level"] is None
        assert bank["entity_type"] == "bank"

        unscored = client.get(COMPANIES, headers=viewer, params={"risk_level": "unscored"}).json()
        assert [item["ticker"] for item in unscored["items"]] == ["BANK1"]

        high = client.get(COMPANIES, headers=viewer, params={"risk_level": "high"}).json()
        assert [item["ticker"] for item in high["items"]] == ["MULTI"]

        asc = client.get(COMPANIES, headers=viewer, params={"sort_by": "score_asc"}).json()
        assert [item["ticker"] for item in asc["items"]] == ["GAP", "MULTI", "BANK1"]


def test_b4_peers_returns_peer_scores_and_risk_levels_even_when_subject_unscored(seeded_settings, login):
    with TestClient(create_app(seeded_settings)) as client:
        with client.app.state.session_factory.begin() as session:
            subj = Company(ticker="NOSCORE", exchange="HOSE", name="No Score Subject")
            p1 = Company(ticker="PEERLO", exchange="HOSE", name="Peer Low")
            p2 = Company(ticker="PEERHI", exchange="HOSE", name="Peer High")
            session.add_all([subj, p1, p2])
            session.flush()
            for comp, assets in [(subj, 100), (p1, 100), (p2, 100)]:
                session.add(FinancialFeature(
                    company_id=comp.id,
                    fiscal_year=2025,
                    feature_data=json.dumps({"total_assets": assets, "reported_financials": {"entity_type": "non_financial"}}),
                ))
            for comp, sc in [(p1, 0.12), (p2, 0.85)]:
                session.add(Score(
                    company_id=comp.id,
                    fiscal_year=2025,
                    score=sc,
                    prediction=sc >= 0.7,
                    threshold=0.7,
                    model_version="test-v1",
                    run_purpose="production",
                    scored_at=datetime(2026, 1, 1),
                ))

        viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}
        resp = client.get(f"{COMPANIES}/NOSCORE/peers?year=2025", headers=viewer)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["score"] is None
        by_ticker = {peer["ticker"]: peer for peer in data["peers"]}
        assert by_ticker["PEERLO"]["score"] == pytest.approx(0.12)
        assert by_ticker["PEERLO"]["risk_level"] == "low"
        assert by_ticker["PEERHI"]["score"] == pytest.approx(0.85)
        assert by_ticker["PEERHI"]["risk_level"] == "high"
