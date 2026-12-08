from datetime import date
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace

import pytest
import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.api.deps import get_current_user
from app.core.exceptions import register_exception_handlers
from app.core.logging import RequestIDMiddleware
from app.modules.inference.loader import load_bootstrap_model
from app.modules.inference.router import get_model, get_prediction_model, router


BASE_URL = "/api/v1/inference"
ARTIFACT = (
    Path(__file__).resolve().parents[4]
    / "release/runtime/financial_distress_model.joblib"
)


@pytest.fixture(scope="module")
def model():
    return load_bootstrap_model(ARTIFACT)


@pytest.fixture
def client(model):
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(role="analyst")
    app.dependency_overrides[get_model] = lambda: model
    app.dependency_overrides[get_prediction_model] = lambda: model
    return TestClient(app)


@pytest.fixture
def statements():
    current = {
        "year": 2025, "total_assets": 1000, "liabilities": 650, "equity": 325,
        "separate_noncontrolling_interest": 25, "current_assets": 160, "current_liabilities": 200,
        "inventories": 50, "cash": 30, "revenue": 800, "net_income": -40, "ebit": 15,
        "interest_expense": 30, "cfo": -65,
    }
    previous = {
        "year": 2024, "total_assets": 800, "liabilities": 400, "equity": 400,
        "current_assets": 300, "current_liabilities": 100, "inventories": 100, "cash": 20,
        "revenue": 500, "net_income": 25, "ebit": 40, "interest_expense": 20, "cfo": 40,
    }
    return {
        "entity_type": "non_financial", "report_scope": "consolidated",
        "current": current, "previous": previous,
    }


def test_report_amounts_match_the_direct_ratio_prediction(client, statements):
    response = client.post(f"{BASE_URL}/predict/statements", json=statements)

    assert response.status_code == 200, response.text
    payload = response.json()
    expected = {
        "debt_to_assets": .65, "equity_to_assets": .325, "current_ratio": .8,
        "quick_ratio": .55, "cash_to_assets": .03, "revenue_to_assets": .8,
        "net_margin": -.05, "roa": -.04, "ebit_to_assets": .015, "interest_to_assets": .03,
        "cfo_to_liabilities": -.1, "cfo_to_assets": -.065,
        "debt_to_assets_lag1": .5, "equity_to_assets_lag1": .5, "current_ratio_lag1": 3,
        "quick_ratio_lag1": 2, "cash_to_assets_lag1": .025, "revenue_to_assets_lag1": .625,
        "net_margin_lag1": .05, "roa_lag1": .03125, "ebit_to_assets_lag1": .05,
        "interest_to_assets_lag1": .025, "cfo_to_liabilities_lag1": .1, "cfo_to_assets_lag1": .05,
    }
    assert payload["features"] == pytest.approx(expected)
    assert payload["forecast_year"] == 2026
    assert payload["current_interest_shortfall"] is True
    direct = client.post(f"{BASE_URL}/predict", json={"features": expected})
    assert direct.status_code == 200, direct.text
    assert payload["scoring"] == direct.json()


def test_undefined_ratios_stay_missing_and_zero_interest_stays_observed(client, statements):
    statements["current"].update(current_liabilities=0, interest_expense=0, revenue=0)

    response = client.post(f"{BASE_URL}/predict/statements", json=statements)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert {key for key, value in payload["features"].items() if value is None} == {
        "current_ratio", "quick_ratio", "net_margin",
    }
    assert payload["features"]["interest_to_assets"] == 0
    assert payload["current_interest_shortfall"] is False


@pytest.mark.parametrize(("period", "edits", "kind"), [
    ("previous", {"year": 2022}, "nonconsecutive_years"),
    ("current", {"equity": 150}, "unbalanced_statement"),
    ("current", {"interest_expense": -30}, "greater_than_equal"),
    ("previous", {"cash": None, "cfo": None, "inventories": None}, "insufficient_ratios"),
    ("previous", {"inventories": 315}, "invalid_component"),
    ("current", {"inventories": 100, "cash": 120}, "invalid_current_components"),
])
def test_inconsistent_reports_return_a_located_error(client, statements, period, edits, kind):
    statements[period].update(edits)

    response = client.post(f"{BASE_URL}/predict/statements", json=statements)

    assert response.status_code == 422
    assert any(
        issue["type"] == kind and issue["location"][:2] == ["body", period]
        for issue in response.json()["detail"]
    )


def test_financial_entities_are_outside_the_model_scope(client, statements):
    statements["entity_type"] = "financial"
    response = client.post(f"{BASE_URL}/predict/statements", json=statements)
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "unsupported_entity_type"


def test_historical_viewer_member_can_score_reports_ratios_and_legacy_batch(client, statements):
    client.app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(role="viewer")
    info = client.get(f"{BASE_URL}/company/model-info")
    assert info.status_code == 200
    assert info.json()["statement_input_supported"]

    response = client.post(f"{BASE_URL}/predict/statements", json=statements)
    assert response.status_code == 200, response.text
    statement = response.json()
    ratios = client.post(f"{BASE_URL}/predict/company-ratios", json={
        "year": 2025, "features": statement["features"], "entity_type": "non_financial",
    })
    assert ratios.status_code == 200, ratios.text
    assert ratios.json() == {k: v for k, v in statement.items() if k != "features"}
    # viewer is a stored compatibility code for Member, including batch inference.
    batch = client.post(f"{BASE_URL}/predict/batch", json=[{"features": statement["features"]}])
    assert batch.status_code == 200, batch.text
    assert len(batch.json()) == 1 and 0 <= batch.json()[0]["score"] <= 1
    assert client.post(f"{BASE_URL}/predict/batch", json=[]).status_code == 422


@pytest.mark.parametrize(("key", "value"), [
    ("interest_to_assets", -.01),
    ("interest_to_assets_lag1", -.01),
    ("quick_ratio", 1.2),
    ("cash_to_assets", 1.01),
])
def test_company_ratios_reject_values_incompatible_with_statement_definitions(client, statements, key, value):
    statement = client.post(f"{BASE_URL}/predict/statements", json=statements).json()
    ratios = {**statement["features"], key: value}
    response = client.post(f"{BASE_URL}/predict/company-ratios", json={
        "year": 2025, "features": ratios, "entity_type": "non_financial",
    })
    assert response.status_code == 422
    assert response.json()["detail"][0]["location"] == ["body", "features", key]


def test_reports_with_missing_ratios_check_the_whole_model_pipeline(client, model, statements):
    training = pd.DataFrame([[0] * 24, [1] * 24], columns=model.feature_names)
    pipeline = make_pipeline(StandardScaler(), LogisticRegression()).fit(training, [0, 1])
    client.app.dependency_overrides[get_model] = lambda: replace(model, model=pipeline, explainer=None)
    statements["current"]["cash"] = None

    response = client.post(f"{BASE_URL}/predict/statements", json=statements)
    assert response.status_code == 422, response.text
    assert response.json()["detail"][0]["type"] == "missing_ratios"


def test_current_year_and_unbalanced_company_ratios_are_rejected_and_missingindicator_is_clean(client, model, statements):
    current_year = dict(statements)
    current_year["current"] = {**statements["current"], "year": date.today().year}
    current_year["previous"] = {**statements["previous"], "year": date.today().year - 1}
    res_year = client.post(f"{BASE_URL}/predict/statements", json=current_year)
    assert res_year.status_code == 422
    assert res_year.json()["detail"][0]["type"] == "future_year"

    valid = client.post(f"{BASE_URL}/predict/statements", json=statements)
    assert valid.status_code == 200, valid.text
    contribs = valid.json()["scoring"]["feature_contributions"] or []
    assert all("missingindicator_" not in c["feature"] for c in contribs)

    unbalanced = {**valid.json()["features"], "equity_to_assets": 0.8}
    res_bal = client.post(f"{BASE_URL}/predict/company-ratios", json={
        "year": 2025, "features": unbalanced, "entity_type": "non_financial",
    })
    assert res_bal.status_code == 422
    assert res_bal.json()["detail"][0]["type"] == "unbalanced_ratios"
