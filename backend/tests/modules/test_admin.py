import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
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
from app.modules.alerts.models import AlertRule
from app.modules.audit.models import AuditLog
from app.modules.companies.models import Company
from app.modules.model_versions.models import ModelVersion
from app.modules.portfolio.service import CACHE_GENERATION_KEY
from app.modules.reporting.models import Report
from app.modules.scores.models import Score
from app.modules.users.models import AccountToken, User
from app.modules.users.service import add_user, issue_account_token
from app.modules.admin.schemas import UserSummary
from app.modules.watchlist.models import Watchlist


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
def admin(seeded_settings, login, database):
    extra_tables = [AccountToken.__table__, Watchlist.__table__, AlertRule.__table__]
    for table in extra_tables:
        table.create(database, checkfirst=True)
    try:
        with TestClient(create_app(seeded_settings)) as client:
            session = login(client, "admin")
            yield client, bearer(session["access_token"]), session["user_info"]["id"]
    finally:
        for table in reversed(extra_tables):
            table.drop(database, checkfirst=True)


def legacy_invited_account(client, email, role="analyst", full_name="New Analyst"):
    """Seed a pre-existing invited account; never call the prohibited admin create API."""
    with client.app.state.session_factory.begin() as session:
        user = add_user(session, email=email, full_name=full_name, role=role,
                        hashed_password="!unusable-invite-pending", password_set_at=None)
        token, _ = issue_account_token(session, user_id=user.id, purpose="invite",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24), created_by=None,
            now=datetime.now(timezone.utc))
        return {**UserSummary.model_validate(user).model_dump(mode="json"), "invite_token": token}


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


def test_member_filter_includes_legacy_members_without_admins(admin):
    client, headers, _ = admin
    result = client.get(ACCOUNTS, headers=headers, params={"role": "analyst"})
    assert result.status_code == 200
    assert {row["role"] for row in result.json()} == {"viewer", "analyst"}


@pytest.mark.parametrize("changes", [
    {},
    {"password": RESET}, {"is_active": False}, {"full_name": "Changed"},
    {"role": "analyst", "full_name": "Changed"}, {"email": "new@example.test"},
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


def test_admin_user_creation_forbids_password(admin):
    client, headers, _ = admin
    response = client.post(ACCOUNTS, headers=headers, json={
        "email": "with-password@example.test", "password": PASSWORD, "role": "viewer",
    })
    assert response.status_code == 422, response.text
    with client.app.state.session_factory() as session:
        assert session.scalar(select(User.id).where(User.email == "with-password@example.test")) is None


def test_admin_cannot_change_an_inactive_users_role(admin, login):
    client, headers, _ = admin
    target = login(client, "viewer")["user_info"]["id"]
    url = f"{ACCOUNTS}/{target}"
    assert client.delete(url, headers=headers).status_code == 204
    response = client.patch(url, headers=headers, json={"role": "analyst"})
    assert response.status_code == 409, response.text
    with client.app.state.session_factory() as session:
        user = session.get(User, target)
        assert (user.role, user.is_active, user.auth_version) == ("viewer", False, 1)


def test_reactivate_restores_login_and_audits_the_state_change(admin, login):
    client, headers, actor_id = admin
    existing = login(client, "viewer")
    target = existing["user_info"]["id"]
    url = f"{ACCOUNTS}/{target}"
    credentials = {"email": "viewer@example.test", "password": "test-fixture-password"}
    assert client.delete(url, headers=headers).status_code == 204
    assert client.post(LOGIN, json=credentials).status_code == 401

    response = client.post(f"{url}/reactivate", headers={**headers, "X-Request-ID": "admin-reactivate"})
    assert response.status_code == 200, response.text
    assert response.json()["id"] == target
    assert response.json()["is_active"] is True
    assert client.get("/api/v1/auth/me", headers=bearer(existing["access_token"])).status_code == 401
    signed_in = client.post(LOGIN, json=credentials)
    assert signed_in.status_code == 200, signed_in.text
    assert signed_in.json()["user_info"] == existing["user_info"]
    with client.app.state.session_factory() as session:
        user = session.get(User, target)
        assert (user.is_active, user.auth_version) == (True, 2)
        event = session.scalars(select(AuditLog).where(AuditLog.request_id == "admin-reactivate")).one()
        assert (event.action, event.user_id, event.entity_type, event.entity_id) == (
            "admin.user.reactivate", actor_id, "user", str(target),
        )
        payload = json.loads(event.payload)
        assert payload == {"before": {**response.json(), "is_active": False}, "after": response.json()}


def test_reactivate_requires_admin_and_a_valid_user_id(admin, login):
    client, headers, actor_id = admin
    url = f"{ACCOUNTS}/{actor_id}/reactivate"
    viewer = bearer(login(client, "viewer")["access_token"])
    assert client.post(url).status_code == 401
    assert client.post(url, headers=viewer).status_code == 403
    assert client.post(f"{ACCOUNTS}/2147483647/reactivate", headers=headers).status_code == 404
    assert client.post(f"{ACCOUNTS}/0/reactivate", headers=headers).status_code == 422


def test_user_lifecycle_permissions_and_audit(admin, monkeypatch):
    client, headers, actor_id = admin
    tracked = headers | {"X-Request-ID": "admin-user-lifecycle"}
    account = legacy_invited_account(client, "new.analyst@example.test")
    url = f"{ACCOUNTS}/{account['id']}"
    denied = client.post(ACCOUNTS, headers=headers, json={"email": "new@example.test", "role": "analyst"})
    assert denied.status_code == 403

    # Reissue invite invalidates the first token and fails once activated.
    reissued = client.post(f"{url}/reissue-invite", headers=headers)
    assert reissued.status_code == 200, reissued.text
    assert reissued.json()["invite_token"] != account["invite_token"]
    assert client.post("/api/v1/auth/activate-invite", json={
        "token": account["invite_token"], "new_password": PASSWORD,
    }).status_code == 400
    activated = client.post("/api/v1/auth/activate-invite", json={
        "token": reissued.json()["invite_token"], "new_password": PASSWORD,
    })
    assert activated.status_code == 200, activated.text
    assert client.post(f"{url}/reissue-invite", headers=headers).status_code == 409

    def sign_in(password):
        return client.post(LOGIN, json={"email": account["email"], "password": password})

    user_headers = bearer(activated.json()["access_token"])
    # Changing legacy member codes retains rules; disabling the account still deactivates them.
    with client.app.state.session_factory.begin() as session:
        rule = AlertRule(
            name="Analyst rule", rule_type="score_threshold", config="{}", owner_id=account["id"], is_active=True,
        )
        session.add(rule)
        session.flush()
        rule_id = rule.id

    # No-op patch suppresses audit & auth_version bump.
    noop = client.patch(url, headers=tracked, json={"role": "analyst"})
    assert noop.status_code == 200
    assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 200

    changed = client.patch(url, headers=tracked, json={"role": "viewer"})
    assert changed.status_code == 200
    assert changed.json()["role"] == "viewer"
    assert changed.json()["full_name"] == "New Analyst"
    assert changed.json()["password_set"] is True
    assert client.get(MODEL_INFO, headers=user_headers).status_code == 401
    with client.app.state.session_factory() as session:
        assert session.get(AlertRule, rule_id).is_active is True

    user_headers = bearer(sign_in(PASSWORD).json()["access_token"])
    assert client.get(MODEL_INFO, headers=user_headers).status_code == 200
    reset = client.patch(url, headers=tracked, json={"password": RESET})
    assert reset.status_code == 422
    assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 200
    assert sign_in(PASSWORD).status_code == 200

    # Admin recovery sends guidance, never a reset credential that bypasses OTP.
    monkeypatch.setattr('app.modules.admin.service.send_password_recovery_guidance', lambda *args, **kwargs: True)
    reset_link = client.post(f"{url}/reset-link", headers=headers)
    assert reset_link.status_code == 200, reset_link.text
    reset_token = reset_link.json()["reset_token"]
    assert reset_token is None

    assert client.delete(url, headers=tracked).status_code == 204
    assert client.post("/api/v1/auth/reset-password", json={
        "token": reset_token, "new_password": RESET,
    }).status_code == 422
    assert client.post(f"{url}/reset-link", headers=headers).status_code == 409
    assert sign_in(PASSWORD).status_code == 401
    inactive = client.get(ACCOUNTS, headers=tracked, params={"role": "viewer", "is_active": "false"})
    assert inactive.status_code == 200
    assert [user["id"] for user in inactive.json()] == [account["id"]]
    assert client.patch(url, headers=tracked, json={"is_active": True}).status_code == 422
    assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 401
    for _ in range(2):
        assert sign_in(PASSWORD).status_code == 401
    throttled = sign_in(PASSWORD)
    assert throttled.status_code == 429
    assert 1 <= int(throttled.headers["Retry-After"]) <= 60
    with client.app.state.session_factory() as session:
        user = session.get(User, account["id"])
        assert user is not None and not user.is_active
        assert user.hashed_password != RESET
        logs = session.scalars(select(AuditLog).where(
            AuditLog.request_id == "admin-user-lifecycle",
        ).order_by(AuditLog.id)).all()
        assert [event.action for event in logs] == [
            "admin.user.update", "admin.user.update", "admin.user.delete",
            "admin.user.list", "admin.user.update",
        ]
        assert all(event.user_id == actor_id and event.created_at for event in logs)
        assert all(event.entity_id == str(account["id"]) for event in logs if event.entity_id is not None)
        assert json.loads(logs[0].payload)["before"]["role"] == "analyst"
        assert json.loads(logs[0].payload)["after"]["role"] == "viewer"
        assert json.loads(logs[1].payload)["status_code"] == 422
        assert json.loads(logs[4].payload)["status_code"] == 422
        for event in logs:
            assert not any(
                secret in event.payload
                for secret in (PASSWORD, RESET, user.hashed_password, account["invite_token"], reissued.json()["invite_token"])
            )


def test_last_active_admin_remains_available(admin):
    client, headers, actor_id = admin
    url = f"{ACCOUNTS}/{actor_id}"
    assert client.patch(url, headers=headers, json={"role": "viewer"}).status_code == 403
    assert client.delete(url, headers=headers).status_code == 409
    second = legacy_invited_account(client, "second-admin@example.test", "admin", "Admin 2")
    assert client.patch(url, headers=headers, json={"role": "analyst"}).status_code == 403
    assert client.get(ACCOUNTS, headers=headers).status_code == 200
    demoted = client.patch(f"{ACCOUNTS}/{second['id']}", headers=headers, json={"role": "analyst"})
    assert demoted.status_code == 200, demoted.text
    assert demoted.json()["role"] == "analyst"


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
    expected_hash = sha256(path.read_bytes()).hexdigest()
    hashes = {
        str(path): expected_hash,
        path.name: expected_hash,
        "missing.pkl": expected_hash,
        **{file.name: sha256(file.read_bytes()).hexdigest() for file in (second_path, broken_path, conflict_path)},
    }
    with client.app.state.session_factory.begin() as session:
        versions = [
            ModelVersion(version=version, artifact_path=artifact_path, stage=stage, metrics='{"auc":0.82}',
                         artifact_sha256=hashes[artifact_path],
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
            artifact_sha256=sha256(seeded_settings.model_path.read_bytes()).hexdigest(),
            feature_names='["leverage","liquidity"]', threshold=0.7, trained_at=datetime(2025, 1, 1),
        ))
    with TestClient(create_app(seeded_settings)) as reloaded:
        assert reloaded.get("/health").status_code == 200
        assert reloaded.get(MODELS, headers=headers).status_code == 200
        assert reloaded.get(MODEL_INFO, headers=headers).status_code == 503


def test_revoked_admin_cannot_complete_promotion_after_validation(admin, seeded_settings, monkeypatch):
    client, headers, actor_id = admin
    second = legacy_invited_account(client, "backup-admin@example.test", "admin")
    assert client.post("/api/v1/auth/activate-invite", json={
        "token": second["invite_token"], "new_password": PASSWORD,
    }).status_code == 200
    sign_in = client.post(LOGIN, json={"email": "backup-admin@example.test", "password": PASSWORD})
    backup = bearer(sign_in.json()["access_token"])
    with client.app.state.session_factory.begin() as session:
        candidate = ModelVersion(
            version="test-v1", artifact_path=seeded_settings.model_path.name, stage="staging", metrics="{}",
            artifact_sha256=sha256(seeded_settings.model_path.read_bytes()).hexdigest(),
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


def test_rollback_is_acyclic_across_three_versions_and_allows_repromote(admin, seeded_settings):
    client, headers, _ = admin
    path = seeded_settings.model_path
    digest = sha256(path.read_bytes()).hexdigest()
    versions = []
    for name in ("test-v1", "test-v2", "test-v3"):
        copy_path = path.with_name(f"{name}.pkl")
        payload = joblib.load(path) | {"model_version": name}
        joblib.dump(payload, copy_path)
        copy_path.with_suffix(".metadata.json").write_text(json.dumps({"model_version": name}), encoding="utf-8")
        copy_hash = sha256(copy_path.read_bytes()).hexdigest()
        versions.append(ModelVersion(
            version=name, model_family="vn_distress", stage="staging",
            artifact_path=copy_path.name, artifact_sha256=copy_hash,
            metrics="{}", feature_names='["leverage","liquidity"]', threshold=0.7,
            trained_at=datetime(2025, 1, 1),
        ))
    with client.app.state.session_factory.begin() as session:
        session.add_all(versions)
        session.flush()
        ids = {row.version: row.id for row in versions}

    for name in ("test-v1", "test-v2", "test-v3"):
        assert client.post(f"{MODELS}/{ids[name]}/promote", headers=headers).status_code == 200

    client.app.state.redis.set(CACHE_GENERATION_KEY, "before-rollback")
    rb1 = client.post(f"{MODELS}/{ids['test-v3']}/rollback", headers=headers)
    assert rb1.status_code == 200, rb1.text
    assert rb1.json()["version"] == "test-v2"
    assert rb1.json()["rollback_target_version"] == "test-v1"
    gen_after_rb1 = client.app.state.redis.get(CACHE_GENERATION_KEY)
    assert isinstance(gen_after_rb1, str) and gen_after_rb1 != "before-rollback" and not gen_after_rb1.startswith("b'")

    listed = {item["version"]: item for item in client.get(MODELS, headers=headers).json()}
    assert listed["test-v3"]["rolled_back_at"] is not None
    assert listed["test-v2"]["rollback_target_version"] == "test-v1"

    # Second rollback must advance backward to test-v1, NEVER ping-pong back to test-v3!
    rb2 = client.post(f"{MODELS}/{ids['test-v2']}/rollback", headers=headers)
    assert rb2.status_code == 200, rb2.text
    assert rb2.json()["version"] == "test-v1"
    assert rb2.json()["rollback_target_version"] is None
    assert client.post(f"{MODELS}/{ids['test-v1']}/rollback", headers=headers).status_code == 409

    # Archived/rolled-back version can still be explicitly re-promoted, clearing rolled_back_at.
    repromoted = client.post(f"{MODELS}/{ids['test-v3']}/promote", headers=headers)
    assert repromoted.status_code == 200, repromoted.text
    assert repromoted.json()["stage"] == "production"
    assert repromoted.json()["rolled_back_at"] is None

    # Explicit target_version_id jumps directly to test-v1.
    explicit = client.post(
        f"{MODELS}/{ids['test-v3']}/rollback", headers=headers, json={"target_version_id": ids["test-v1"]},
    )
    assert explicit.status_code == 200, explicit.text
    assert explicit.json()["version"] == "test-v1"


def test_multi_family_governance_isolates_vn_distress_and_us_bankruptcy(admin, seeded_settings, tmp_path):
    from pathlib import Path
    from shutil import copytree

    client, headers, _ = admin
    release_src = Path(__file__).resolve().parents[3] / "release" / "bankruptcy"
    us_dir = seeded_settings.model_path.parent / "us-v1"
    copytree(release_src, us_dir)
    us_manifest = json.loads((us_dir / "manifest.json").read_text(encoding="utf-8"))
    us_meta = json.loads((us_dir / "metadata.json").read_text(encoding="utf-8"))
    vn_digest = sha256(seeded_settings.model_path.read_bytes()).hexdigest()

    with client.app.state.session_factory.begin() as session:
        vn = ModelVersion(
            version="test-v1", model_family="vn_distress", stage="staging",
            artifact_path=seeded_settings.model_path.name, artifact_sha256=vn_digest,
            metrics="{}", feature_names='["leverage","liquidity"]', threshold=0.7,
            trained_at=datetime(2025, 1, 1),
        )
        us = ModelVersion(
            version=us_meta["model_version"], model_family="us_bankruptcy", stage="staging",
            artifact_path="us-v1/model.joblib", artifact_sha256=us_manifest["model.joblib"],
            metrics="{}", feature_names=json.dumps([f"X{i}" for i in range(1, 19)]),
            threshold=us_meta["threshold"], trained_at=datetime(2025, 1, 1),
        )
        session.add_all([vn, us])
        session.flush()
        vn_id, us_id = vn.id, us.id

    assert client.post(f"{MODELS}/{vn_id}/promote", headers=headers).status_code == 200
    us_promoted = client.post(f"{MODELS}/{us_id}/promote", headers=headers)
    assert us_promoted.status_code == 200, us_promoted.text
    assert us_promoted.json()["model_family"] == "us_bankruptcy"

    with client.app.state.session_factory() as session:
        assert session.get(ModelVersion, vn_id).stage == "production"
        assert session.get(ModelVersion, us_id).stage == "production"

    # Batch scoring rejects us_bankruptcy models and cross-family rollback is rejected.
    batch = client.post(f"{ADMIN}/jobs/batch-scoring", headers=headers, json={"year": 2025, "model_version_id": us_id})
    assert batch.status_code == 422, batch.text
    cross = client.post(f"{MODELS}/{vn_id}/rollback", headers=headers, json={"target_version_id": us_id})
    assert cross.status_code == 422, cross.text

    ready = client.get("/ready")
    assert ready.status_code == 200, ready.text
    checks = ready.json()["checks"]
    assert checks["vn_distress_model"] == "ok"
    assert checks["us_bankruptcy_model"] == "ok"


def test_batch_scoring_requires_production_vn_distress_when_omitted_and_audits_202(admin, seeded_settings, monkeypatch):
    from types import SimpleNamespace

    client, headers, actor_id = admin
    missing = client.post(f"{ADMIN}/jobs/batch-scoring", headers=headers, json={"year": 2025})
    assert missing.status_code == 409

    digest = sha256(seeded_settings.model_path.read_bytes()).hexdigest()
    with client.app.state.session_factory.begin() as session:
        session.add(ModelVersion(
            version="vn-prod-batch", model_family="vn_distress", stage="production",
            artifact_path=seeded_settings.model_path.name, artifact_sha256=digest,
            metrics="{}", feature_names='["leverage","liquidity"]', threshold=0.7,
            trained_at=datetime(2025, 1, 1),
        ))

    monkeypatch.setattr(
        client.app.state.celery,
        "send_task",
        lambda *_args, **_kwargs: SimpleNamespace(id="11111111-1111-1111-1111-111111111111"),
    )
    accepted = client.post(
        f"{ADMIN}/jobs/batch-scoring",
        headers=headers | {"X-Request-ID": "batch-202-audit"},
        json={"year": 2025},
    )
    assert accepted.status_code == 202, accepted.text
    with client.app.state.session_factory() as session:
        log = session.scalar(select(AuditLog).where(AuditLog.request_id == "batch-202-audit"))
        assert log is not None
        assert log.action == "admin.job.batch_scoring"
        assert log.user_id == actor_id
        assert json.loads(log.payload)["status_code"] == 202


def test_smtp_mailer_delivery_and_fallback_to_manual_link(admin, monkeypatch):
    import smtplib

    client, headers, _ = admin
    sent_messages = []

    class DummySMTP:
        def __init__(self, host, port, timeout=None):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self, *, context=None):
            pass

        def login(self, user, password):
            pass

        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setattr(smtplib, "SMTP", DummySMTP)
    client.app.state.settings.smtp_host = "smtp.example.test"
    client.app.state.settings.smtp_from_email = "noreply@example.test"
    client.app.state.settings.app_public_url = "https://riskdesk.example"

    account = legacy_invited_account(client, "smtp-ok@example.test")
    emailed = client.post(f"{ACCOUNTS}/{account['id']}/reissue-invite", headers=headers)
    assert emailed.status_code == 200, emailed.text
    assert emailed.json()["invite_delivery"] == "email"
    assert emailed.json()["invite_token"] is None
    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == "smtp-ok@example.test"
    assert "https://riskdesk.example/#/activate?token=" in sent_messages[0].get_content()

    class FailingSMTP(DummySMTP):
        def send_message(self, msg):
            raise smtplib.SMTPException("relay rejected")

    monkeypatch.setattr(smtplib, "SMTP", FailingSMTP)
    account = legacy_invited_account(client, "smtp-fail@example.test")
    fallback = client.post(f"{ACCOUNTS}/{account['id']}/reissue-invite", headers=headers)
    assert fallback.status_code == 200, fallback.text
    assert fallback.json()["invite_delivery"] == "manual_link"
    assert fallback.json()["invite_token"]
