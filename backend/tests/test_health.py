from collections import OrderedDict
from contextlib import ExitStack, contextmanager
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from socket import socket

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import make_url

from app import main
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.runtime import cached_bankruptcy_model


@pytest.fixture
def closed_loopback_port():
    # Reserve the port without listening so connection attempts fail reliably.
    with socket() as endpoint:
        endpoint.bind(("127.0.0.1", 0))
        yield endpoint.getsockname()[1]


@contextmanager
def unavailable_registry(database):
    with database.begin() as connection:
        connection.exec_driver_sql("EXEC sp_rename N'model_versions', N'unavailable_model_versions', N'OBJECT'")
    try:
        yield
    finally:
        with database.begin() as connection:
            connection.exec_driver_sql("EXEC sp_rename N'unavailable_model_versions', N'model_versions', N'OBJECT'")


def test_openapi_reports_the_current_release():
    assert main.app.openapi()["info"]["version"] == "1.0.0"


def test_health_is_independent_of_dependencies(seeded_settings, closed_loopback_port):
    offline_database = make_url(seeded_settings.database_url).set(host="127.0.0.1", port=closed_loopback_port)
    settings = seeded_settings.model_copy(update={
        "database_url": offline_database.render_as_string(hide_password=False),
        "redis_url": f"redis://127.0.0.1:{closed_loopback_port}/3",
    })
    with TestClient(main.create_app(settings)) as client:
        response = client.get("/health", headers={"X-Request-ID": "test-request"})
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert response.headers["X-Request-ID"] == "test-request"
        ready = client.get("/ready")
        assert ready.status_code == 503
        assert ready.json() == {
            "status": "not_ready",
            "checks": {
                "database": "unavailable", "redis": "unavailable", "model": "unavailable",
                "vn_distress_model": "unavailable", "us_bankruptcy_model": "unavailable",
            },
        }


def test_ready_reports_dependency_failure_and_recovery(seeded_settings, closed_loopback_port):
    settings = seeded_settings.model_copy(update={"redis_url": f"redis://127.0.0.1:{closed_loopback_port}/3"})
    with Redis.from_url(seeded_settings.redis_url) as restored_redis, TestClient(main.create_app(settings)) as client:
        failing = client.get("/ready")
        assert failing.status_code == 503
        assert failing.json() == {
            "status": "not_ready",
            "checks": {
                "database": "ok", "redis": "unavailable", "model": "ok",
                "vn_distress_model": "ok", "us_bankruptcy_model": "unavailable",
            },
        }
        assert restored_redis.ping()
        client.app.state.redis = restored_redis
        recovered = client.get("/ready")
        assert recovered.status_code == 200
        assert recovered.json() == {
            "status": "ready",
            "checks": {
                "database": "ok", "redis": "ok", "model": "ok",
                "vn_distress_model": "ok", "us_bankruptcy_model": "unavailable",
            },
        }


def test_registry_failure_preserves_health_without_loading_bootstrap_model(seeded_settings, database):
    with unavailable_registry(database), TestClient(main.create_app(seeded_settings)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        ready = client.get("/ready")
        assert ready.status_code == 503
        assert ready.json() == {
            "status": "not_ready",
            "checks": {
                "database": "ok", "redis": "ok", "model": "unavailable",
                "vn_distress_model": "unavailable", "us_bankruptcy_model": "unavailable",
            },
        }
        assert client.app.state.bootstrap_model is None
        assert client.app.state.model is None


def test_ready_recovers_bootstrap_model_after_registry_reconnects(seeded_settings, database):
    manifest = seeded_settings.model_path.with_name("checksums.sha256")
    expected_sha256 = manifest.read_text(encoding="utf-8").split()[0]
    with ExitStack() as resources:
        with unavailable_registry(database):
            client = resources.enter_context(TestClient(main.create_app(seeded_settings)))
            assert client.app.state.model is None
            assert client.get("/ready").status_code == 503

        ready = client.get("/ready")
        assert ready.status_code == 200
        assert ready.json() == {
            "status": "ready",
            "checks": {
                "database": "ok", "redis": "ok", "model": "ok",
                "vn_distress_model": "ok", "us_bankruptcy_model": "unavailable",
            },
        }
        assert client.app.state.model.model_version == "test-v1"
        assert client.app.state.model.artifact_sha256 == expected_sha256


def test_cached_bankruptcy_model_initializes_cache_under_lock(seeded_settings, database):
    release_dir = Path(__file__).resolve().parents[2] / "release" / "bankruptcy"
    from app.db.install_release import install_bankruptcy_model

    summary = install_bankruptcy_model(database, seeded_settings, release_dir)
    with TestClient(main.create_app(seeded_settings)) as client:
        with client.app.state.session_factory() as session:
            from sqlalchemy import select

            version = session.scalar(
                select(ModelVersion).where(ModelVersion.version == summary["model_version"])
            )
            assert version is not None

        del client.app.state.bankruptcy_models
        loaded = cached_bankruptcy_model(client.app.state, version)
        assert loaded.metadata["model_version"] == summary["model_version"]
        assert isinstance(client.app.state.bankruptcy_models, OrderedDict)
        assert version.id in client.app.state.bankruptcy_models


def test_load_startup_model_delegates_to_activate_model_without_crashing(seeded_settings):
    seeded_settings.model_path.unlink()
    with TestClient(main.create_app(seeded_settings)) as client:
        assert client.app.state.model is None
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
