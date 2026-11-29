import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import select

from app.core import security
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.users.models import User

LOGIN = "/api/v1/auth/login"
REGISTER = "/api/v1/auth/register"
ME = "/api/v1/auth/me"
INFERENCE = "/api/v1/inference"
SCORING_INPUT = {"features": {"liquidity": 1.0, "leverage": 0.9}}


@pytest.fixture
def client(seeded_settings):
    with TestClient(create_app(seeded_settings)) as client:
        yield client


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_existing_user_can_log_in_and_view_profile(client, login):
    token = login(client, "analyst")

    assert token["token_type"] == "bearer"
    assert token["expires_in"] == 420
    claims = jwt.get_unverified_claims(token["access_token"])
    assert claims["exp"] - claims["iat"] == 420
    profile = client.get(ME, headers=bearer(token["access_token"]))
    assert profile.status_code == 200
    assert token["user_info"] == profile.json()
    assert profile.json() == {
        "id": token["user_info"]["id"],
        "email": "analyst@example.test",
        "full_name": "Test analyst",
        "role": "analyst",
    }


def test_registration_creates_a_viewer_with_a_reusable_login(client):
    credentials = {"email": " New.User@example.test ", "password": "registration-password", "full_name": " Nguyễn An "}
    assert client.get(REGISTER).json() == {"enabled": True}
    response = client.post(REGISTER, json=credentials)
    assert response.status_code == 201
    account = response.json()
    profile = account["user_info"]
    assert profile == {"id": profile["id"], "email": "new.user@example.test", "full_name": "Nguyễn An", "role": "viewer"}
    headers = bearer(account["access_token"])
    assert client.get(ME, headers=headers).json() == profile
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 403
    assert client.post(LOGIN, json={"email": profile["email"], "password": credentials["password"]}).json()["user_info"] == profile

    with client.app.state.session_factory() as session:
        assert security.verify_password(credentials["password"], session.get(User, profile["id"]).hashed_password)
        assert session.scalar(select(AuditLog).where(AuditLog.action == "register")).user_id == profile["id"]


def test_registration_rejects_duplicate_emails_roles_and_invalid_passwords(client):
    credentials = {"email": "Viewer@EXAMPLE.TEST", "password": "registration-password", "full_name": "Nguyễn An"}
    assert client.post(REGISTER, json=credentials).status_code == 409
    credentials["email"] = "new@example.test"
    assert client.post(REGISTER, json={**credentials, "role": "admin"}).status_code == 422
    for password in ("short", "ế" * 25, "abc\x00defgh"):
        response = client.post(REGISTER, json={**credentials, "password": password})
        assert response.status_code == 422
        assert password not in response.text


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_registration_is_disabled_in_deployments(client, environment):
    client.app.state.settings.env = environment
    assert client.get(REGISTER).json() == {"enabled": False}
    response = client.post(REGISTER, json={
        "email": "new@example.test", "password": "registration-password", "full_name": "Nguyễn An",
    })
    assert response.status_code == 403


@pytest.mark.parametrize("email,password", [
    ("analyst@example.test", "incorrect"),
    ("missing@example.test", "test-fixture-password"),
    ("analyst@example.test", "é" * 37),
])
def test_invalid_credentials_return_401(client, email, password):
    response = client.post(LOGIN, json={"email": email, "password": password})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_expired_signed_token_returns_401(client, login, seeded_settings):
    token = login(client, "analyst")["access_token"]
    claims = jwt.get_unverified_claims(token)
    claims["iat"] = datetime.now(UTC) - timedelta(minutes=10)
    claims["exp"] = datetime.now(UTC) - timedelta(minutes=3)
    expired = jwt.encode(claims, seeded_settings.jwt_secret.get_secret_value(), algorithm="HS256")

    response = client.get(ME, headers=bearer(expired))

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_token_is_rejected_at_its_expiration_second(client, login, seeded_settings, monkeypatch):
    claims = jwt.get_unverified_claims(login(client, "analyst")["access_token"])
    token = jwt.encode(claims, seeded_settings.jwt_secret.get_secret_value(), algorithm="HS256")

    class ExpirationTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(claims["exp"], tz=tz)

    monkeypatch.setattr(security, "datetime", ExpirationTime)

    assert client.get(ME, headers=bearer(token)).status_code == 401


def test_invalid_token_returns_401(client):
    assert client.get(ME, headers=bearer("invalid-token")).status_code == 401


@pytest.mark.parametrize("method,path,body", [
    ("POST", "/predict", SCORING_INPUT),
    ("POST", "/predict/batch", [SCORING_INPUT]),
    ("GET", "/model-info", None),
])
def test_technical_inference_routes_reject_missing_token_and_viewer(client, login, method, path, body):
    viewer = login(client, "viewer")["access_token"]

    url = INFERENCE + path
    assert client.request(method, url, json=body).status_code == 401
    assert client.request(method, url, json=body, headers=bearer(viewer)).status_code == 403
    assert client.get(ME, headers=bearer(viewer)).status_code == 200


def test_personal_inference_requires_a_session_and_checks_the_active_contract(client, login):
    info = f"{INFERENCE}/company/model-info"
    ratios = f"{INFERENCE}/predict/company-ratios"
    data = {**SCORING_INPUT, "year": 2025, "entity_type": "non_financial"}
    assert client.get(info).status_code == 401
    assert client.post(ratios, json=data).status_code == 401

    headers = bearer(login(client, "viewer")["access_token"])
    model_info = client.get(info, headers=headers)
    assert model_info.status_code == 200
    assert model_info.json()["statement_input_supported"] is False
    assert client.post(ratios, json=data, headers=headers).status_code == 409


def test_inference_uses_current_role_and_rejects_inactive_user(client, login):
    auth = login(client, "analyst")
    headers = bearer(auth["access_token"])
    url = f"{INFERENCE}/predict"

    assert client.post(url, json=SCORING_INPUT, headers=headers).status_code == 200
    with client.app.state.session_factory.begin() as session:
        session.get(User, auth["user_info"]["id"]).role = "viewer"
    assert client.post(url, json=SCORING_INPUT, headers=headers).status_code == 403
    with client.app.state.session_factory.begin() as session:
        session.get(User, auth["user_info"]["id"]).is_active = False
    assert client.get(ME, headers=headers).status_code == 401


def test_audit_records_only_marked_routes_including_denied_requests(client, login):
    viewer = login(client, "viewer")
    analyst = login(client, "analyst")
    headers = bearer(analyst["access_token"])
    url = f"{INFERENCE}/predict"

    assert client.get(ME, headers=headers).status_code == 200
    assert client.get(f"{INFERENCE}/model-info", headers=headers).status_code == 200
    assert client.post(LOGIN, json={"email": "analyst@example.test", "password": "bad"}).status_code == 401
    assert client.post(url, json=SCORING_INPUT).status_code == 401
    assert client.post(url, json=SCORING_INPUT, headers=bearer(viewer["access_token"])).status_code == 403
    assert client.post(url, json=SCORING_INPUT, headers={**headers, "X-Request-ID": "audit-test"}).status_code == 200
    assert client.post(f"{url}/batch", json=[SCORING_INPUT], headers=headers).status_code == 200

    with client.app.state.session_factory() as session:
        rows = session.scalars(select(AuditLog).order_by(AuditLog.id)).all()

    viewer_id = viewer["user_info"]["id"]
    analyst_id = analyst["user_info"]["id"]
    assert len(rows) == 7
    expected = [
        ("login", viewer_id, LOGIN, 200),
        ("login", analyst_id, LOGIN, 200),
        ("login", None, LOGIN, 401),
        ("predict", None, url, 401),
        ("predict", viewer_id, url, 403),
        ("predict", analyst_id, url, 200),
        ("predict", analyst_id, f"{url}/batch", 200),
    ]
    for row, (action, user_id, endpoint, status_code) in zip(rows, expected, strict=True):
        assert (row.action, row.user_id) == (action, user_id)
        payload = json.loads(row.payload)
        assert payload.keys() == {"method", "endpoint", "status_code", "duration_ms"}
        assert payload["method"] == "POST"
        assert payload["endpoint"] == endpoint
        assert payload["status_code"] == status_code
        assert payload["duration_ms"] >= 0
    assert rows[5].request_id == "audit-test"
