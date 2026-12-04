import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.modules.companies.models import Company, FinancialFeature
from app.modules.screening.models import ScreeningView
from app.modules.scores.models import Score


SCREENING = "/api/v1/screening"
AND_FILTER = {
    "year": 2025,
    "logic": "AND",
    "conditions": {
        "leverage": {"operator": "gt", "value": 0.7},
        "liquidity": {"operator": "lt", "value": 0},
    },
}


@pytest.fixture
def client(database, seeded_settings):
    ScreeningView.__table__.create(database)
    try:
        with TestClient(create_app(seeded_settings)) as client:
            with client.app.state.session_factory.begin() as session:
                for ticker, year, financials, scores in [
                    ("AAA", 2025, {"leverage": 0.8, "liquidity": -0.1}, {"test-v1": 0.8, "retired": 0.99}),
                    ("AAB", 2025, {"leverage": 1.1, "liquidity": 0.3}, {"test-v1": 0.8}),
                    ("AAC", 2025, {"leverage": 0.2, "liquidity": -0.2}, {"test-v1": 0.95}),
                    ("AAD", 2025, {"leverage": 0.9, "liquidity": -0.3}, {"retired": 0.85}),
                    ("AAE", 2025, {"leverage": "not a number", "liquidity": 0, "reported_ratios": {"liquidity": 4}}, {"test-v1": 0.4}),
                    ("AAF", 2025, None, {"test-v1": 0.7}),
                    ("OLD", 2024, {"leverage": 0.9, "liquidity": -0.4}, {"test-v1": 0.9}),
                ]:
                    company = Company(ticker=ticker, name=ticker, exchange="HOSE")
                    session.add(company)
                    session.flush()
                    if financials is not None:
                        session.add(FinancialFeature(
                            company_id=company.id, fiscal_year=year, feature_data=json.dumps(
                                financials | ({"reported_financials": {"exchange": "HNX"}} if ticker == "AAD" else {}),
                            ),
                        ))
                    session.add_all([
                        Score(company_id=company.id, fiscal_year=year, model_version=version,
                              threshold=0.7, score=score, prediction=score >= 0.7)
                        for version, score in scores.items()
                    ])
            yield client
    finally:
        ScreeningView.__table__.drop(database)


@pytest.fixture
def analyst(client, login):
    return {"Authorization": f"Bearer {login(client, 'analyst')['access_token']}"}


def tickers(items):
    return [item["ticker"] for item in items]


def test_filter_intersects_two_financial_conditions_in_the_selected_year(client, analyst):
    response = client.post(f"{SCREENING}/filter", headers=analyst, json=AND_FILTER)
    assert response.status_code == 200, response.text
    assert tickers(response.json()) == ["AAA", "AAD"]
    assert response.json()[0]["features"] == {"leverage": 0.8, "liquidity": -0.1}


def test_filter_combines_score_and_financial_features(client, analyst):
    conditions = AND_FILTER["conditions"] | {"score": {"operator": "gt", "value": 0.6}}
    response = client.post(f"{SCREENING}/filter", headers=analyst, json=AND_FILTER | {"conditions": conditions})
    assert response.status_code == 200, response.text
    assert tickers(response.json()) == ["AAA"]


def test_financial_screens_include_reported_ratios_for_unscored_companies(client, analyst):
    with client.app.state.session_factory.begin() as session:
        row = session.scalar(select(FinancialFeature).join(Company).where(Company.ticker == "AAD"))
        row.feature_data = '{"reported_ratios":{"liquidity":0.4}}'
    response = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 2025, "conditions": {"liquidity": {"operator": "eq", "value": 0.4}},
    })
    assert response.status_code == 200, response.text
    assert tickers(response.json()) == ["AAD"]
    assert response.json()[0]["score"] is None
    assert response.json()[0]["features"]["liquidity"] == 0.4


def test_exchange_limits_ranking_filters_and_saved_views(client, analyst):
    options = client.get(f"{SCREENING}/options", headers=analyst)
    assert options.json() == {"years": [2025, 2024], "metrics": ["leverage", "liquidity"], "threshold": 0.7}
    ranking = client.get(f"{SCREENING}/ranking?year=2025&exchange=HNX", headers=analyst).json()
    assert ranking["total"] == 1
    assert tickers(ranking["items"]) == ["AAD"]
    assert ranking["items"][0]["exchange"] == "HNX"
    request = AND_FILTER | {"exchange": "HNX"}
    filtered = client.post(f"{SCREENING}/filter", headers=analyst, json=request)
    assert filtered.status_code == 200, filtered.text
    assert tickers(filtered.json()) == ["AAD"]
    saved = client.post(f"{SCREENING}/views", headers=analyst, json={"name": "HNX", "filters": request})
    assert saved.status_code == 201, saved.text
    view = saved.json()
    assert view["filters"] == request
    assert client.get(f"{SCREENING}/views/{view['id']}/run", headers=analyst).json() == filtered.json()
    assert client.post(f"{SCREENING}/filter", headers=analyst, json={"year": 2025, "conditions": {}}).status_code == 422
    exchange_only = client.post(f"{SCREENING}/filter", headers=analyst, json={"year": 2025, "exchange": "HNX", "conditions": {}})
    assert tickers(exchange_only.json()) == ["AAD"]


def test_filter_unions_conditions_even_when_financial_data_is_missing(client, analyst):
    response = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 2025,
        "logic": "OR",
        "conditions": {
            "leverage": {"operator": "gte", "value": 0.9},
            "score": {"operator": "in", "value": [0.7, 0.95]},
        },
    })
    assert response.status_code == 200, response.text
    assert tickers(response.json()) == ["AAC", "AAB", "AAF", "AAD"]


@pytest.mark.parametrize(("condition", "expected"), [
    ({"operator": "between", "value": [0.8, 0.9]}, ["AAA", "AAD"]),
    ({"operator": "lte", "value": 0.8}, ["AAC", "AAA"]),
    ({"operator": "eq", "value": 0.8}, ["AAA"]),
])
def test_filter_compares_features_numerically(client, analyst, condition, expected):
    response = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 2025, "conditions": {"leverage": condition},
    })
    assert response.status_code == 200, response.text
    assert tickers(response.json()) == expected


def test_filter_displays_the_same_feature_value_used_for_matching(client, analyst):
    with client.app.state.session_factory.begin() as session:
        financials = session.scalar(select(FinancialFeature).join(Company).where(Company.ticker == "AAE"))
        financials.feature_data = '{"leverage":0.85,"leverage":0.1,"liquidity":"1_000"}'
    response = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 2025, "conditions": {"leverage": {"operator": "eq", "value": 0.85}},
    })
    assert response.status_code == 200, response.text
    assert tickers(response.json()) == ["AAE"]
    assert response.json()[0]["features"] == {"leverage": 0.85}


@pytest.mark.parametrize(("feature", "label"), [("debt_to_assets", "debt_to_assets"), ("\ud800", r"\ud800")])
def test_filter_rejects_a_metric_outside_the_loaded_model(client, analyst, feature, label):
    response = client.post(
        f"{SCREENING}/filter", headers=analyst | {"Content-Type": "application/json"},
        content=json.dumps({"year": 2025, "conditions": {feature: {"operator": "gt", "value": 0.7}}}),
    )
    assert response.status_code == 400
    assert label in response.json()["detail"]
    assert "test-v1" in response.json()["detail"]


@pytest.mark.parametrize("condition", [
    {"operator": "between", "value": [0.9, 0.1]},
    {"operator": "in", "value": []},
    {"operator": "gt", "value": True},
])
def test_filter_rejects_invalid_operator_operands(client, analyst, condition):
    response = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 2025, "conditions": {"leverage": condition},
    })
    assert response.status_code == 422


def test_filter_rejects_non_finite_number_with_a_validation_response(client, analyst):
    response = client.post(
        f"{SCREENING}/filter", headers=analyst | {"Content-Type": "application/json"},
        content='{"year":2025,"conditions":{"leverage":{"operator":"gt","value":1e999}}}',
    )
    assert response.status_code == 422


def test_ranking_paginates_unique_companies_in_stable_score_order(client, analyst):
    response = client.get(f"{SCREENING}/ranking?year=2025&page=2&page_size=2", headers=analyst)
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["page"], result["page_size"], result["total"]) == (2, 2, 6)
    assert tickers(result["items"]) == ["AAB", "AAF"]
    assert [item["score"] for item in result["items"]] == [0.8, 0.7]
    full_page = client.get(f"{SCREENING}/ranking?year=2025&order=asc", headers=analyst).json()
    assert tickers(full_page["items"]) == ["AAE", "AAF", "AAA", "AAB", "AAC", "AAD"]
    assert full_page["items"][-1]["score"] is None


def test_ranking_sorts_by_a_model_feature_as_a_number(client, analyst):
    response = client.get(f"{SCREENING}/ranking?year=2025&sort_by=leverage&order=desc", headers=analyst)
    assert response.status_code == 200, response.text
    assert tickers(response.json()["items"]) == ["AAB", "AAD", "AAA", "AAC", "AAE", "AAF"]


def test_saved_view_replays_the_same_filter_after_restart(client, analyst, seeded_settings):
    filtered = client.post(f"{SCREENING}/filter", headers=analyst, json=AND_FILTER)
    assert filtered.status_code == 200, filtered.text
    saved = client.post(f"{SCREENING}/views", headers=analyst, json={
        "name": "Nợ cao", "filters": AND_FILTER,
    })
    assert saved.status_code == 201, saved.text
    view = saved.json()
    assert view["filters"] == AND_FILTER
    with client.app.state.session_factory.begin() as session:
        stored = session.get(ScreeningView, view["id"])
        stored.created_at = (datetime.now(timezone.utc) - timedelta(days=1)).replace(tzinfo=None)

    with TestClient(create_app(seeded_settings)) as reopened:
        replayed = reopened.get(f"{SCREENING}/views/{view['id']}/run", headers=analyst)
    assert replayed.status_code == 200, replayed.text
    assert replayed.json() == filtered.json()


def test_saved_views_are_private_to_the_owner_and_can_be_deleted(client, analyst, login):
    admin = {"Authorization": f"Bearer {login(client, 'admin')['access_token']}"}
    saved = client.post(f"{SCREENING}/views", headers=analyst, json={"name": "Private", "filters": AND_FILTER})
    assert saved.status_code == 201, saved.text
    path = f"{SCREENING}/views/{saved.json()['id']}"
    assert client.get(f"{SCREENING}/views", headers=analyst).json() == [saved.json()]
    assert client.get(f"{SCREENING}/views", headers=admin).json() == []
    assert client.get(f"{path}/run", headers=admin).status_code == 404
    assert client.delete(path, headers=admin).status_code == 404
    assert client.delete(path, headers=analyst).status_code == 204
    assert client.get(f"{path}/run", headers=analyst).status_code == 404
    assert client.get(f"{SCREENING}/views", headers=analyst).json() == []
    assert client.get(f"{SCREENING}/views").status_code == 401


def test_saved_view_name_respects_sql_server_unicode_width(client, analyst):
    url = f"{SCREENING}/views"
    emoji = "\U0001F4C8"
    invalid = client.post(url, headers=analyst, json={"name": emoji * 128, "filters": AND_FILTER})
    assert invalid.status_code == 422, invalid.text
    valid_name = emoji * 127 + "A"
    valid = client.post(url, headers=analyst, json={"name": valid_name, "filters": AND_FILTER})
    assert valid.status_code == 201, valid.text
    assert valid.json()["name"] == valid_name


def test_filter_accepts_risk_level_without_conditions_and_rejects_all_empty(client, analyst):
    for payload in (
        {"year": 2025, "conditions": {}},
        {"year": 2025, "conditions": {}, "risk_level": None, "from_risk_level": None},
        {"year": 2025, "conditions": {}, "risk_level": "critical"},
        {"year": 2025, "conditions": {}, "from_risk_level": "unscored"},
        {"year": 2025, "conditions": {}, "risk_level": "medium", "extra_field": 1},
    ):
        assert client.post(f"{SCREENING}/filter", headers=analyst, json=payload).status_code == 422

    medium = client.post(f"{SCREENING}/filter", headers=analyst, json={"year": 2025, "conditions": {}, "risk_level": "medium"})
    assert medium.status_code == 200, medium.text
    assert tickers(medium.json()) == ["AAE"]

    high = client.post(f"{SCREENING}/filter", headers=analyst, json={"year": 2025, "conditions": {}, "risk_level": "high"})
    assert high.status_code == 200, high.text
    assert tickers(high.json()) == ["AAC", "AAA", "AAB", "AAF"]

    unscored = client.post(f"{SCREENING}/filter", headers=analyst, json={"year": 2025, "conditions": {}, "risk_level": "unscored"})
    assert unscored.status_code == 200, unscored.text
    assert tickers(unscored.json()) == ["AAD"]


def test_filter_risk_level_respects_exact_threshold_boundaries(client, analyst):
    with client.app.state.session_factory.begin() as session:
        for ticker, score, threshold in [
            ("BHI", 0.7, 0.7),
            ("BMH", 0.69995, 0.7),
            ("BML", 0.35, 0.7),
            ("BLO", 0.34995, 0.7),
            ("AHI", 0.2, 0.2),
            ("AMD", 0.19995, 0.2),
        ]:
            company = Company(ticker=ticker, name=ticker, exchange="HOSE")
            session.add(company)
            session.flush()
            session.add(Score(
                company_id=company.id,
                fiscal_year=2025,
                model_version="test-v1",
                threshold=threshold,
                score=score,
                prediction=score >= threshold,
                run_purpose="production",
            ))

    high = client.post(f"{SCREENING}/filter", headers=analyst, json={"year": 2025, "conditions": {}, "risk_level": "high"})
    medium = client.post(f"{SCREENING}/filter", headers=analyst, json={"year": 2025, "conditions": {}, "risk_level": "medium"})
    low = client.post(f"{SCREENING}/filter", headers=analyst, json={"year": 2025, "conditions": {}, "risk_level": "low"})

    assert set(tickers(high.json())) & {"BHI", "BMH", "BML", "BLO", "AHI", "AMD"} == {"BHI", "AHI"}
    assert set(tickers(medium.json())) & {"BHI", "BMH", "BML", "BLO", "AHI", "AMD"} == {"BMH", "BML", "AMD"}
    assert set(tickers(low.json())) & {"BHI", "BMH", "BML", "BLO", "AHI", "AMD"} == {"BLO"}


def test_filter_from_risk_level_applies_top_level_and_and_matches_saved_views(client, analyst):
    with client.app.state.session_factory.begin() as session:
        existing = {
            c.ticker: c
            for c in session.scalars(select(Company).where(Company.ticker.in_(["AAA", "AAB", "AAC", "AAD", "AAE"])))
        }
        # AAA: 2024 production medium (0.5) -> 2025 high (0.8)
        session.add(Score(
            company_id=existing["AAA"].id, fiscal_year=2024, model_version="test-v1",
            threshold=0.7, score=0.5, prediction=False, run_purpose="production",
        ))
        # AAB: 2024 shadow medium (0.5) -> must be ignored by from_risk_level
        session.add(Score(
            company_id=existing["AAB"].id, fiscal_year=2024, model_version="test-v1",
            threshold=0.7, score=0.5, prediction=False, run_purpose="shadow",
        ))
        # AAC: 2024 retired medium (0.5) -> must be ignored by from_risk_level
        session.add(Score(
            company_id=existing["AAC"].id, fiscal_year=2024, model_version="retired",
            threshold=0.7, score=0.5, prediction=False, run_purpose="production",
        ))
        # AAD: 2024 production medium (0.5) -> 2025 unscored under test-v1
        session.add(Score(
            company_id=existing["AAD"].id, fiscal_year=2024, model_version="test-v1",
            threshold=0.7, score=0.5, prediction=False, run_purpose="production",
        ))
        # AAE: 2024 production low (0.2) -> 2025 medium (0.4)
        session.add(Score(
            company_id=existing["AAE"].id, fiscal_year=2024, model_version="test-v1",
            threshold=0.7, score=0.2, prediction=False, run_purpose="production",
        ))
        # ZZZ: matches OR conditions, 2025 medium (0.4), 2024 low (0.2)
        zzz = Company(ticker="ZZZ", name="ZZZ", exchange="HOSE")
        session.add(zzz)
        session.flush()
        session.add(FinancialFeature(company_id=zzz.id, fiscal_year=2025, feature_data='{"leverage": 1.0, "liquidity": 0.1}'))
        session.add_all([
            Score(company_id=zzz.id, fiscal_year=2024, model_version="test-v1", threshold=0.7, score=0.2, prediction=False),
            Score(company_id=zzz.id, fiscal_year=2025, model_version="test-v1", threshold=0.7, score=0.4, prediction=False),
            Score(company_id=zzz.id, fiscal_year=1, model_version="test-v1", threshold=0.7, score=0.2, prediction=False),
        ])
        # ZZW: matches OR conditions and 2024 low (0.2), but 2025 high (0.85)
        zzw = Company(ticker="ZZW", name="ZZW", exchange="HOSE")
        session.add(zzw)
        session.flush()
        session.add(FinancialFeature(company_id=zzw.id, fiscal_year=2025, feature_data='{"leverage": 1.0, "liquidity": 0.1}'))
        session.add_all([
            Score(company_id=zzw.id, fiscal_year=2024, model_version="test-v1", threshold=0.7, score=0.2, prediction=False),
            Score(company_id=zzw.id, fiscal_year=2025, model_version="test-v1", threshold=0.7, score=0.85, prediction=True),
        ])

    from_medium = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 2025, "conditions": {}, "from_risk_level": "medium",
    })
    assert from_medium.status_code == 200, from_medium.text
    assert tickers(from_medium.json()) == ["AAA", "AAD"]

    med_to_high_payload = {
        "year": 2025, "conditions": {}, "from_risk_level": "medium", "risk_level": "high",
    }
    med_to_high = client.post(f"{SCREENING}/filter", headers=analyst, json=med_to_high_payload)
    assert med_to_high.status_code == 200, med_to_high.text
    assert tickers(med_to_high.json()) == ["AAA"]

    med_to_unscored = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 2025, "conditions": {}, "from_risk_level": "medium", "risk_level": "unscored",
    })
    assert med_to_unscored.status_code == 200, med_to_unscored.text
    assert tickers(med_to_unscored.json()) == ["AAD"]

    # OR conditions must still intersect with top-level risk_level and from_risk_level
    or_with_bands = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 2025,
        "logic": "OR",
        "conditions": {
            "leverage": {"operator": "gte", "value": 0.9},
            "score": {"operator": "eq", "value": 0.8},
        },
        "risk_level": "medium",
        "from_risk_level": "low",
    })
    assert or_with_bands.status_code == 200, or_with_bands.text
    assert tickers(or_with_bands.json()) == ["ZZZ"]

    # year <= 1 with from_risk_level must return empty without querying fiscal_year == 0
    year_one = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 1, "conditions": {}, "from_risk_level": "low",
    })
    assert year_one.status_code == 200, year_one.text
    assert year_one.json() == []

    # Saved view persists and replays risk_level + from_risk_level identically
    saved = client.post(f"{SCREENING}/views", headers=analyst, json={
        "name": "Medium to High", "filters": med_to_high_payload,
    })
    assert saved.status_code == 201, saved.text
    view = saved.json()
    assert view["filters"]["risk_level"] == "high"
    assert view["filters"]["from_risk_level"] == "medium"
    replayed = client.get(f"{SCREENING}/views/{view['id']}/run", headers=analyst)
    assert replayed.status_code == 200, replayed.text
    assert replayed.json() == med_to_high.json()


def test_screening_routes_enforce_roles_and_audit_failures_only(client, analyst, login):
    from app.modules.audit.models import AuditLog

    viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}
    assert client.get(f"{SCREENING}/options").status_code == 401
    assert client.get(f"{SCREENING}/options", headers=viewer).status_code == 200

    ok_rid = "scr-ok-1"
    assert client.get(f"{SCREENING}/options", headers=analyst | {"X-Request-ID": ok_rid}).status_code == 200
    assert client.get(f"{SCREENING}/ranking?year=2025", headers=analyst | {"X-Request-ID": ok_rid}).status_code == 200
    assert client.post(f"{SCREENING}/filter", headers=analyst | {"X-Request-ID": ok_rid}, json=AND_FILTER).status_code == 200
    assert client.get(f"{SCREENING}/views", headers=analyst | {"X-Request-ID": ok_rid}).status_code == 200
    with client.app.state.session_factory() as session:
        assert session.scalars(select(AuditLog).where(AuditLog.request_id == ok_rid)).all() == []

    fail_rid = "scr-fail-404"
    assert client.get(f"{SCREENING}/views/999999/run", headers=analyst | {"X-Request-ID": fail_rid}).status_code == 404
    with client.app.state.session_factory() as session:
        events = session.scalars(select(AuditLog).where(AuditLog.request_id == fail_rid)).all()
        assert len(events) == 1
        assert events[0].entity_type == "endpoint"
        assert json.loads(events[0].payload)["status_code"] == 404


def test_transition_filter_matches_portfolio_transitions_one_to_one(client, analyst):
    with client.app.state.session_factory.begin() as session:
        existing = {
            c.ticker: c
            for c in session.scalars(select(Company).where(Company.ticker.in_(["AAA", "AAB", "AAC", "AAD", "AAE"])))
        }
        # AAA: 2024 medium (0.5) -> 2025 high (0.8)  [entered_high]
        # AAB: 2024 high (0.85) -> 2025 high (0.8)   [stayed high]
        # AAC: 2024 low (0.2) -> 2025 high (0.95)    [entered_high]
        # AAD: 2024 high (0.8) -> 2025 unscored      [must NOT count in improved_from_high]
        # AAE: 2024 high (0.8) -> 2025 medium (0.4)  [improved_from_high]
        # IMP_LOW: 2024 high (0.9) -> 2025 low (0.1) [improved_from_high]
        # SHW: 2024 shadow low (0.1) -> 2025 high (0.9) [ignored]
        imp_low = Company(ticker="IMPLOW", name="IMPLOW", exchange="HOSE")
        shw = Company(ticker="SHW", name="SHW", exchange="HOSE")
        session.add_all([imp_low, shw])
        session.flush()
        session.add_all([
            Score(company_id=existing["AAA"].id, fiscal_year=2024, model_version="test-v1", threshold=0.7, score=0.5, prediction=False),
            Score(company_id=existing["AAB"].id, fiscal_year=2024, model_version="test-v1", threshold=0.7, score=0.85, prediction=True),
            Score(company_id=existing["AAC"].id, fiscal_year=2024, model_version="test-v1", threshold=0.7, score=0.2, prediction=False),
            Score(company_id=existing["AAD"].id, fiscal_year=2024, model_version="test-v1", threshold=0.7, score=0.8, prediction=True),
            Score(company_id=existing["AAE"].id, fiscal_year=2024, model_version="test-v1", threshold=0.7, score=0.8, prediction=True),
            Score(company_id=imp_low.id, fiscal_year=2024, model_version="test-v1", threshold=0.7, score=0.9, prediction=True),
            Score(company_id=imp_low.id, fiscal_year=2025, model_version="test-v1", threshold=0.7, score=0.1, prediction=False),
            Score(company_id=shw.id, fiscal_year=2024, model_version="test-v1", threshold=0.7, score=0.1, prediction=False, run_purpose="shadow"),
            Score(company_id=shw.id, fiscal_year=2025, model_version="test-v1", threshold=0.7, score=0.9, prediction=True),
        ])

    transitions = client.get("/api/v1/portfolio/transitions?year=2025", headers=analyst)
    assert transitions.status_code == 200, transitions.text
    portfolio_counts = transitions.json()

    entered = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 2025, "conditions": {}, "transition": "entered_high",
    })
    assert entered.status_code == 200, entered.text
    assert tickers(entered.json()) == ["AAC", "AAA"]
    assert len(entered.json()) == portfolio_counts["upgraded_to_high"]

    improved = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 2025, "conditions": {}, "transition": "improved_from_high",
    })
    assert improved.status_code == 200, improved.text
    assert tickers(improved.json()) == ["AAE", "IMPLOW"]
    assert len(improved.json()) == portfolio_counts["improved_from_high"]

    rank_entered = client.get(f"{SCREENING}/ranking?year=2025&transition=entered_high", headers=analyst)
    assert rank_entered.status_code == 200, rank_entered.text
    assert rank_entered.json()["total"] == portfolio_counts["upgraded_to_high"]
    assert tickers(rank_entered.json()["items"]) == ["AAC", "AAA"]

    year_one = client.post(f"{SCREENING}/filter", headers=analyst, json={
        "year": 1, "conditions": {}, "transition": "entered_high",
    })
    assert year_one.status_code == 200
    assert year_one.json() == []


def test_patch_screening_view_renames_and_updates_filters_owner_only(client, analyst, login):
    from app.modules.audit.models import AuditLog

    admin = {"Authorization": f"Bearer {login(client, 'admin')['access_token']}"}
    saved = client.post(f"{SCREENING}/views", headers=analyst, json={"name": "Original", "filters": AND_FILTER})
    assert saved.status_code == 201
    view_id = saved.json()["id"]
    path = f"{SCREENING}/views/{view_id}"

    assert client.patch(path, headers=admin, json={"name": "Stolen"}).status_code == 404
    for bad in ({}, {"name": None}, {"filters": None}):
        assert client.patch(path, headers=analyst, json=bad).status_code == 422

    new_filters = {"year": 2025, "conditions": {"leverage": {"operator": "gt", "value": 1.0}}}
    renamed = client.patch(
        path, headers=analyst | {"X-Request-ID": "patch-view-1"},
        json={"name": "Renamed View", "filters": new_filters},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Renamed View"
    assert renamed.json()["filters"] == {"logic": "AND", **new_filters}

    replayed = client.get(f"{path}/run", headers=analyst)
    assert replayed.status_code == 200
    assert tickers(replayed.json()) == ["AAB"]

    with client.app.state.session_factory() as session:
        logs = session.scalars(select(AuditLog).where(
            AuditLog.request_id == "patch-view-1", AuditLog.action == "view.update",
        )).all()
        assert len(logs) == 1
        assert logs[0].entity_id == str(view_id)
