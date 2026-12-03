import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
from shutil import copyfile
from threading import Event

import joblib
import pytest
from fastapi.testclient import TestClient
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select

from app.main import create_app
from app.modules.admin import service as admin_service
from app.modules.audit.models import AuditLog
from app.modules.companies.models import Company
from app.modules.model_versions.models import ModelVersion
from app.modules.reporting.models import Report
from app.modules.scores.models import Score
from app.modules.users.models import User


ADMIN = "/api/v1/admin"
LOGIN = "/api/v1/auth/login"
MODEL_INFO = "/api/v1/inference/model-info"
ACCOUNTS = f"{ADMIN}/users"
AUDIT = f"{ADMIN}/audit-logs"
MODELS = f"{ADMIN}/model-versions"
PASSWORD = "First-analyst-password"
RESET = "Second-analyst-password"


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin(seeded_settings, login):
    with TestClient(create_app(seeded_settings)) as client:
        session = login(client, "admin")
        yield client, bearer(session["access_token"]), session["user_info"]["id"]


def test_non_admin_cannot_access_any_admin_route(admin, login):
    client, _, _ = admin
    analyst = bearer(login(client, "analyst")["access_token"])
    for method, url, body in [
        ("GET", ACCOUNTS, None), ("POST", ACCOUNTS, {}),
        ("PATCH", f"{ACCOUNTS}/1", {}), ("DELETE", f"{ACCOUNTS}/1", None),
        ("GET", AUDIT, None), ("GET", MODELS, None), ("POST", f"{MODELS}/1/promote", None),
    ]:
        assert client.request(method, url, json=body).status_code == 401
        assert client.request(method, url, headers=analyst, json=body).status_code == 403


@pytest.mark.parametrize("changes", [
    {"password": RESET}, {"is_active": False},
    {"role": "viewer", "password": RESET},
    {"role": "viewer", "is_active": False},
])
def test_admin_can_only_patch_user_role(admin, login, changes):
    client, headers, _ = admin
    account = login(client, "analyst")
    user_id = account["user_info"]["id"]
    with client.app.state.session_factory() as session:
        user = session.get(User, user_id)
        before = (user.role, user.is_active, user.hashed_password, user.auth_version)
    response = client.patch(f"{ACCOUNTS}/{user_id}", headers=headers, json=changes)
    assert response.status_code == 422, response.text
    with client.app.state.session_factory() as session:
        user = session.get(User, user_id)
        assert (user.role, user.is_active, user.hashed_password, user.auth_version) == before
    assert client.get("/api/v1/auth/me", headers=bearer(account["access_token"])).status_code == 200


def test_user_lifecycle_permissions_and_audit(admin):
    client, headers, actor_id = admin
    tracked = headers | {"X-Request-ID": "admin-user-lifecycle"}
    created = client.post(ACCOUNTS, headers=tracked, json={
        "email": " New.Analyst@example.test ", "password": PASSWORD, "role": "analyst",
    })
    assert created.status_code == 201, created.text
    account = created.json()
    assert account["email"] == "new.analyst@example.test"
    assert account["is_active"] is True
    assert set(account) == {"id", "email", "full_name", "role", "is_active", "created_at"}
    url = f"{ACCOUNTS}/{account['id']}"
    duplicate = client.post(ACCOUNTS, headers=headers, json={
        "email": "NEW.ANALYST@example.test", "password": PASSWORD, "role": "viewer",
    })
    assert duplicate.status_code == 409
    assert client.patch(url, headers=headers, json={"password": "é" * 37}).status_code == 422

    def sign_in(password):
        return client.post(LOGIN, json={"email": account["email"], "password": password})

    authenticated = sign_in(PASSWORD)
    assert authenticated.status_code == 200
    user_headers = bearer(authenticated.json()["access_token"])
    changed = client.patch(url, headers=tracked, json={"role": "viewer"})
    assert changed.status_code == 200 and changed.json()["role"] == "viewer"
    assert client.get(MODEL_INFO, headers=user_headers).status_code == 401
    user_headers = bearer(sign_in(PASSWORD).json()["access_token"])
    assert client.get(MODEL_INFO, headers=user_headers).status_code == 403
    reset = client.patch(url, headers=tracked, json={"password": RESET})
    assert reset.status_code == 422
    assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 200
    assert sign_in(RESET).status_code == 401
    assert sign_in(PASSWORD).status_code == 200

    assert client.delete(url, headers=tracked).status_code == 204
    assert sign_in(PASSWORD).status_code == 401
    inactive = client.get(ACCOUNTS, headers=tracked, params={"role": "viewer", "is_active": "false"})
    assert inactive.status_code == 200
    assert [user["id"] for user in inactive.json()] == [account["id"]]
    assert client.patch(url, headers=tracked, json={"is_active": True}).status_code == 422
    assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 401
    assert sign_in(PASSWORD).status_code == 401
    with client.app.state.session_factory() as session:
        user = session.get(User, account["id"])
        assert user is not None and not user.is_active
        assert user.hashed_password != RESET
        logs = session.scalars(select(AuditLog).where(
            AuditLog.request_id == "admin-user-lifecycle",
        ).order_by(AuditLog.id)).all()
        assert [event.action for event in logs] == [
            "admin.user.create", "admin.user.update", "admin.user.update", "admin.user.delete",
            "admin.user.list", "admin.user.update",
        ]
        assert all(event.user_id == actor_id and event.created_at for event in logs)
        assert all(event.entity_id == str(account["id"]) for event in logs if event.entity_id is not None)
        assert json.loads(logs[1].payload)["before"]["role"] == "analyst"
        assert json.loads(logs[1].payload)["after"]["role"] == "viewer"
        assert json.loads(logs[2].payload)["status_code"] == 422
        assert json.loads(logs[5].payload)["status_code"] == 422
        for event in logs:
            assert not any(secret in event.payload for secret in (PASSWORD, RESET, user.hashed_password))


def test_last_active_admin_remains_available(admin):
    client, headers, actor_id = admin
    url = f"{ACCOUNTS}/{actor_id}"
    assert client.patch(url, headers=headers, json={"role": "viewer"}).status_code == 409
    assert client.delete(url, headers=headers).status_code == 409
    second = client.post(ACCOUNTS, headers=headers, json={
        "role": "admin", "email": "second-admin@example.test", "password": PASSWORD, "full_name": "Admin 2",
    })
    assert second.status_code == 201
    assert client.patch(url, headers=headers, json={"role": "viewer"}).status_code == 200
    assert client.get(ACCOUNTS, headers=headers).status_code == 401


def test_export_audit_filter_paginates_and_preserves_provenance(admin, tmp_path, database):
    client, headers, actor_id = admin
    client.app.state.settings.reports_storage_path = tmp_path / "reports"
    Report.__table__.create(database)
    try:
        with client.app.state.session_factory.begin() as session:
            company = Company(ticker="AAA", name="Company AAA", exchange="HOSE")
            session.add(company)
            session.flush()
            session.add(Score(
                company_id=company.id, fiscal_year=2025, score=0.81, threshold=0.7,
                prediction=True, model_version="test-v1",
            ))
            session.add_all([
                AuditLog(user_id=actor_id, action=action, entity_type="report", entity_id=identifier,
                         created_at=datetime(2025, 1, day), payload=json.dumps({"ticker": "AAA"}))
                for action, identifier, day in [
                    ("export_report", "legacy", 12), ("report.create", "early", 11),
                    ("report.download", "download", 11), ("report.create", "outside", 10),
                ]
            ])
        created = client.post("/api/v1/reports/company/AAA", headers=headers)
        assert created.status_code == 201, created.text
        id = created.json()["report_id"]
        params = {"user_id": actor_id, "action": "export_report", "entity_type": "report"}
        result = client.get(AUDIT, headers=headers, params=params)
        assert result.status_code == 200, result.text
        latest = result.json()["items"][0]
        assert latest["entity_id"] == str(id) and latest["action"] == "report.create"
        assert latest["payload"]["ticker"] == "AAA" and latest["payload"]["model_version"] == "test-v1"
        dated = params | {"date_from": "2025-01-11T07:00:00+07:00", "date_to": "2025-01-12", "page_size": 1}
        for page, identifier in [(1, "legacy"), (2, "early"), (3, None)]:
            response = client.get(AUDIT, headers=headers, params=dated | {"page": page})
            assert response.status_code == 200
            response = response.json()
            assert response["total"] == 2 and response["page"] == page and response["page_size"] == 1
            assert [item["entity_id"] for item in response["items"]] == ([identifier] if identifier else [])
        first = client.get(AUDIT, headers=headers, params={"page_size": 1}).json()
        second = client.get(AUDIT, headers=headers, params={
            "page_size": 1, "page": 2, "snapshot_id": first["snapshot_id"],
        }).json()
        assert first["items"][0]["id"] != second["items"][0]["id"]
        assert second["total"] == first["total"]
        assert client.get(AUDIT, headers=headers, params={"date_from": "2025-01-13", "date_to": "2025-01-12"}).status_code == 422
        with client.app.state.session_factory() as session:
            assert session.scalar(select(AuditLog.id).where(
                AuditLog.action == "admin.audit_log.list", AuditLog.user_id == actor_id,
            ).limit(1)) is not None
    finally:
        Report.__table__.drop(database)


def test_promote_is_atomic_and_model_info_switches_without_reload(admin, seeded_settings):
    client, headers, actor_id = admin
    path = seeded_settings.model_path
    second_path = path.with_name("candidate.pkl")
    copyfile(path, second_path)
    broken_path = path.with_name("broken.pkl")
    broken = joblib.load(path)
    broken["feature_names"] = ["leverage", "liquidity"]
    scaler_name = broken["pipeline"].steps[0][0]
    broken["pipeline"].steps[0] = (scaler_name, StandardScaler())
    joblib.dump(broken, broken_path)
    conflict_path = path.with_name("conflict.pkl")
    conflicting = joblib.load(path) | {"model_version": "another-version"}
    joblib.dump(conflicting, conflict_path)
    conflict_path.with_suffix(".metadata.json").write_text('{"model_version":"conflict"}', encoding="utf-8")
    with client.app.state.session_factory.begin() as session:
        versions = [
            ModelVersion(version=version, artifact_path=artifact_path, stage=stage, metrics='{"auc":0.82}',
                         feature_names='["leverage","liquidity"]', threshold=0.7, trained_at=datetime(2025, 1, 1))
            for version, artifact_path, stage in [
                ("test-v1", str(path), "production"),
                ("test-v2", second_path.name, "staging"),
                ("unavailable", "missing.pkl", "staging"),
                ("mismatch", path.name, "staging"),
                ("broken", broken_path.name, "staging"),
                ("conflict", conflict_path.name, "staging"),
            ]
        ]
        session.add_all(versions)
        session.flush()
        ids = {version.version: version.id for version in versions}
    assert client.get(MODEL_INFO, headers=headers).json()["model_version"] == "test-v1"
    for bad_version in ("unavailable", "mismatch", "broken", "conflict"):
        denied = client.post(f"{MODELS}/{ids[bad_version]}/promote", headers=headers)
        assert denied.status_code == 409
    listed = client.get(MODELS, headers=headers).json()
    assert next(version for version in listed if version["version"] == "test-v1")["stage"] == "production"
    promoted = client.post(f"{MODELS}/{ids['test-v2']}/promote", headers=headers | {"X-Request-ID": "promote-v2"})
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["stage"] == "production"
    assert promoted.json()["promoted_by"] == actor_id
    assert promoted.json()["metrics"] == {"auc": 0.82}
    assert client.post(f"{MODELS}/{ids['test-v2']}/promote", headers=headers).status_code == 409
    assert client.get(MODEL_INFO, headers=headers).json()["model_version"] == "test-v2"
    with TestClient(create_app(seeded_settings)) as reloaded:
        model_info = reloaded.get(MODEL_INFO, headers=headers)
        assert model_info.status_code == 200
        assert model_info.json()["model_version"] == "test-v2"
        prediction = reloaded.post("/api/v1/inference/predict", headers=headers, json={
            "features": {"leverage": 0.8, "liquidity": 1},
        })
        assert prediction.status_code == 200 and prediction.json()["model_version"] == "test-v2"
    with client.app.state.session_factory() as session:
        assert session.get(ModelVersion, ids["test-v1"]).stage == "archived"
        assert session.get(ModelVersion, ids["unavailable"]).stage == "staging"
        log = session.scalar(select(AuditLog).where(AuditLog.request_id == "promote-v2"))
        assert (log.action, log.user_id, log.entity_type, log.entity_id) == (
            "admin.model_version.promote", actor_id, "model_version", str(ids["test-v2"]),
        )
        assert json.loads(log.payload)["previous_production_versions"] == ["test-v1"]
        assert json.loads(log.payload).get("artifact_sha256") == sha256(second_path.read_bytes()).hexdigest()

    replacement = joblib.load(second_path)
    replacement["pipeline"].steps[-1][1].coef_ *= -1
    joblib.dump(replacement, second_path)
    with TestClient(create_app(seeded_settings)) as reloaded:
        assert reloaded.get(MODELS, headers=headers).status_code == 200
        assert reloaded.get(MODEL_INFO, headers=headers).status_code == 503


def test_role_elevation_requires_a_new_token(admin, login):
    client, headers, _ = admin
    analyst = login(client, "analyst")
    analyst_id = analyst["user_info"]["id"]
    old_token = bearer(analyst["access_token"])
    assert client.patch(f"{ACCOUNTS}/{analyst_id}", headers=headers, json={"role": "admin"}).status_code == 200
    assert client.get(ACCOUNTS, headers=old_token).status_code == 401
    new_token = bearer(login(client, "analyst")["access_token"])
    assert client.get(ACCOUNTS, headers=new_token).status_code == 200


def test_invalid_production_artifact_keeps_admin_api_available(admin, seeded_settings):
    client, headers, _ = admin
    with client.app.state.session_factory.begin() as session:
        session.add(ModelVersion(
            version="missing-production", artifact_path="missing.pkl", stage="production", metrics="{}",
            feature_names='["leverage","liquidity"]', threshold=0.7, trained_at=datetime(2025, 1, 1),
        ))
    with TestClient(create_app(seeded_settings)) as reloaded:
        assert reloaded.get("/health").status_code == 200
        assert reloaded.get(MODELS, headers=headers).status_code == 200
        assert reloaded.get(MODEL_INFO, headers=headers).status_code == 503


def test_revoked_admin_cannot_complete_promotion_after_validation(admin, seeded_settings, monkeypatch):
    client, headers, actor_id = admin
    second = client.post(ACCOUNTS, headers=headers, json={
        "role": "admin", "email": "backup-admin@example.test", "password": PASSWORD,
    })
    assert second.status_code == 201
    sign_in = client.post(LOGIN, json={"email": "backup-admin@example.test", "password": PASSWORD})
    backup = bearer(sign_in.json()["access_token"])
    with client.app.state.session_factory.begin() as session:
        candidate = ModelVersion(
            version="test-v1", artifact_path=seeded_settings.model_path.name, stage="staging", metrics="{}",
            feature_names='["leverage","liquidity"]', threshold=0.7, trained_at=datetime(2025, 1, 1),
        )
        session.add(candidate)
        session.flush()
        model_id = candidate.id

    started = Event()
    proceed = Event()
    load = admin_service.load_registered_model

    def delayed_validation(version, settings):
        started.set()
        assert proceed.wait(timeout=10)
        return load(version, settings)

    monkeypatch.setattr(admin_service, "load_registered_model", delayed_validation)
    with ThreadPoolExecutor(max_workers=1) as requests:
        promotion = requests.submit(client.post, f"{MODELS}/{model_id}/promote", headers=headers)
        try:
            assert started.wait(timeout=10)
            assert client.delete(f"{ACCOUNTS}/{actor_id}", headers=backup).status_code == 204
        finally:
            proceed.set()
        assert promotion.result(timeout=10).status_code == 401
    with client.app.state.session_factory() as session:
        assert session.get(ModelVersion, model_id).stage == "staging"
