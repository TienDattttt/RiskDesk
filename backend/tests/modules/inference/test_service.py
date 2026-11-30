import json
from dataclasses import replace
from unittest.mock import Mock

import joblib
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


API = "/api/v1/inference"
FEATURES = {"liquidity": 1.0, "leverage": 0.9}


@pytest.fixture
def client(seeded_settings, login):
    with TestClient(create_app(seeded_settings)) as client:
        token = login(client, "analyst")["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        yield client


def test_predict_returns_class_one_score_and_contributions(client):
    response = client.post(f"{API}/predict", json={"features": FEATURES})

    assert response.status_code == 200
    payload = response.json()
    assert payload["score"] == pytest.approx(0.82866, abs=0.001)
    assert payload["prediction"] == 1
    assert payload["threshold_used"] == 0.7
    assert payload["model_version"] == "test-v1"
    contributions = {item["feature"]: item["contribution"] for item in payload["feature_contributions"]}
    assert contributions.keys() == FEATURES.keys()
    assert all(value > 0 for value in contributions.values())


def test_prediction_survives_explainer_failure(client, caplog):
    def explanation_failed(_inputs):
        raise ValueError("cannot explain these inputs")

    state = client.app.state
    explainer = replace(state.model.explainer, compute=explanation_failed)
    state.model = replace(state.model, explainer=explainer)

    response = client.post(f"{API}/predict", json={"features": FEATURES})

    assert response.status_code == 200
    assert response.json()["prediction"] == 1
    assert response.json()["feature_contributions"] is None
    assert "cannot explain these inputs" in caplog.text


@pytest.mark.parametrize(("features", "invalid_feature"), [
    ({"leverage": 0.9}, "liquidity"),
    ({**FEATURES, "extra": 3}, "extra"),
    ({**FEATURES, "liquidity": "NaN"}, "liquidity"),
])
def test_invalid_features_return_422(client, features, invalid_feature):
    response = client.post(f"{API}/predict", json={"features": features})

    assert response.status_code == 422
    assert invalid_feature in response.text


def test_empty_batch_returns_400(client):
    response = client.post(f"{API}/predict/batch", json=[])

    assert response.status_code == 400


def test_openapi_documents_inference_validation_responses(client):
    schema = client.get("/openapi.json").json()

    for route in ("/predict", "/predict/batch"):
        validation = schema["paths"][API + route]["post"]["responses"]["422"]
        assert validation["content"]["application/json"]["schema"]["$ref"].endswith(
            "/ScoringValidationResponse"
        )


def test_nonfinite_json_number_returns_422(client):
    response = client.post(
        f"{API}/predict", content='{"features":{"leverage":0.9,"liquidity":1e309}}',
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert "finite_number" in response.text


def test_batch_scores_in_one_call_and_preserves_row_order(client, monkeypatch):
    model = client.app.state.model.model
    predict = Mock(wraps=model.predict_proba)
    monkeypatch.setattr(model, "predict_proba", predict)

    response = client.post(f"{API}/predict/batch", json=[
        {"features": FEATURES}, {"features": {"leverage": 0.1, "liquidity": 2.0}},
    ])

    assert response.status_code == 200
    assert [item["prediction"] for item in response.json()] == [1, 0]
    assert predict.call_count == 1
    assert len(predict.call_args.args[0]) == 2


def test_model_info_uses_startup_artifact(seeded_settings, login, monkeypatch, capsys):
    deserialize = Mock(wraps=joblib.load)
    monkeypatch.setattr(joblib, "load", deserialize)
    with TestClient(create_app(seeded_settings)) as client:
        token = login(client, "admin")["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        response = client.get(f"{API}/model-info")
        assert client.post(f"{API}/predict", json={"features": FEATURES}).status_code == 200
        assert client.get(f"{API}/model-info").json() == response.json()

    assert response.status_code == 200
    assert response.json()["model_version"] == "test-v1"
    assert response.json()["feature_names"] == ["leverage", "liquidity"]
    assert response.json()["threshold"] == 0.7
    assert response.json()["loaded_at"].endswith("Z")
    # The bankruptcy release is independent and may also deserialize at startup.
    # This assertion concerns reuse of the original distress artifact only.
    assert sum(
        getattr(call.args[0], "name", None) == str(seeded_settings.model_path)
        for call in deserialize.call_args_list
    ) == 1
    assert capsys.readouterr().err.count("inference_model_loaded") == 1


def test_startup_rejects_feature_order_mismatch(model_file, monkeypatch):
    monkeypatch.setattr("app.main.production_version", lambda _session_factory: None)
    model_file.with_suffix(".metadata.json").write_text(
        json.dumps({"feature_names": ["liquidity", "leverage"]}), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="Feature mismatch"):
        with TestClient(create_app(Settings(model_path=model_file))):
            pass


def test_startup_reports_missing_artifact(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.production_version", lambda _session_factory: None)
    with pytest.raises(FileNotFoundError, match="Inference model file.*missing.pkl"):
        with TestClient(create_app(Settings(model_path=tmp_path / "missing.pkl"))):
            pass
