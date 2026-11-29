from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError
from sqlalchemy.exc import SQLAlchemyError

from app import main
from app.api import router as health_routes
from app.core.config import Settings
from app.modules.model_versions import runtime


def test_openapi_reports_the_current_release():
    assert main.app.openapi()["info"]["version"] == "1.0.0"


def test_health_is_independent_of_dependencies(monkeypatch):
    monkeypatch.setattr(main, "production_version", Mock(return_value=None))
    load = Mock(return_value=object())
    monkeypatch.setattr(main, "load_model", load)
    app = main.create_app(Settings(model_path=Path("test-model.pkl")))
    database = Mock(side_effect=RuntimeError("database must not be checked"))
    monkeypatch.setattr(health_routes, "check_database", database)

    with TestClient(app) as client:
        app.state.redis.ping = Mock(side_effect=ConnectionError)
        response = client.get("/health", headers={"X-Request-ID": "test-request"})
        assert client.get("/health").status_code == 200
        app.state.redis.ping.assert_not_called()

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"] == "test-request"
    load.assert_called_once_with(Path("test-model.pkl"))
    database.assert_not_called()


def test_ready_reports_dependency_failure_and_recovery(monkeypatch):
    monkeypatch.setattr(main, "production_version", Mock(return_value=None))
    monkeypatch.setattr(runtime, "production_version", Mock(return_value=None))
    monkeypatch.setattr(main, "load_model", Mock(return_value=object()))
    monkeypatch.setattr(health_routes, "check_database", Mock())
    app = main.create_app(Settings())

    with TestClient(app) as client:
        app.state.redis.ping = Mock(side_effect=[ConnectionError("unavailable"), True])
        failing = client.get("/ready")
        recovered = client.get("/ready")

    assert failing.status_code == 503
    assert failing.json() == {
        "status": "not_ready",
        "checks": {"database": "ok", "redis": "unavailable", "model": "ok"},
    }
    assert recovered.status_code == 200
    assert recovered.json()["status"] == "ready"


def test_registry_failure_preserves_health_without_loading_bootstrap_model(monkeypatch):
    monkeypatch.setattr(main, "production_version", Mock(side_effect=SQLAlchemyError("registry unavailable")))
    monkeypatch.setattr(runtime, "production_version", main.production_version)
    fallback = Mock()
    monkeypatch.setattr(main, "load_model", fallback)
    monkeypatch.setattr(health_routes, "check_database", Mock())
    app = main.create_app(Settings())

    with TestClient(app) as client:
        app.state.redis.ping = Mock(return_value=True)
        assert client.get("/health").status_code == 200
        ready = client.get("/ready")
        assert ready.status_code == 503
        assert ready.json()["checks"]["model"] == "unavailable"
    fallback.assert_not_called()


def test_ready_recovers_bootstrap_model_after_registry_reconnects(monkeypatch):
    monkeypatch.setattr(main, "production_version", Mock(side_effect=SQLAlchemyError("registry unavailable")))
    monkeypatch.setattr(runtime, "production_version", Mock(return_value=None))
    monkeypatch.setattr(runtime, "load_model", Mock(return_value=object()))
    monkeypatch.setattr(health_routes, "check_database", Mock())

    with TestClient(main.create_app(Settings())) as client:
        assert client.app.state.model is None
        client.app.state.redis.ping = Mock(return_value=True)
        ready = client.get("/ready")
        assert ready.status_code == 200
        assert ready.json()["checks"]["model"] == "ok"
