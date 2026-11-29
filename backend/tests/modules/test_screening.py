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
