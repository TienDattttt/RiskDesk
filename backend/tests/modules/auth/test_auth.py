import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from socket import AF_INET, SOCK_STREAM, socket

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import select

from app.core import security
from app.db.create_admin import create_admin
from app.db.reset_password import reset_user_password
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.auth.schemas import RegistrationRequest
from app.modules.users.models import AccountToken, User

LOGIN = "/api/v1/auth/login"
REGISTER = "/api/v1/auth/register"
ME = "/api/v1/auth/me"
LOGOUT = "/api/v1/auth/logout"
CHANGE_PASSWORD = "/api/v1/auth/change-password"
ACTIVATE_INVITE = "/api/v1/auth/activate-invite"
FORGOT_PASSWORD = "/api/v1/auth/forgot-password"
RESET_PASSWORD = "/api/v1/auth/reset-password"
USERS_ME = "/api/v1/users/me"
USERS_ASSIGNABLE = "/api/v1/users/assignable"
INFERENCE = "/api/v1/inference"
SCORING_INPUT = {"features": {"liquidity": 1.0, "leverage": 0.9}}


@pytest.fixture
def client(seeded_settings, database):
    AccountToken.__table__.create(database, checkfirst=True)
    try:
        with TestClient(create_app(seeded_settings)) as client:
            yield client
    finally:
        AccountToken.__table__.drop(database, checkfirst=True)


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


def test_uppercase_login_matches_a_legacy_mixed_case_email(client):
    with client.app.state.session_factory.begin() as session:
        account = session.scalar(select(User).where(User.email == "analyst@example.test"))
        account.email = "Analyst@example.test"
    response = client.post(LOGIN, json={
        "email": "ANALYST@EXAMPLE.TEST", "password": "test-fixture-password",
    })
    assert response.status_code == 200, response.text
    assert response.json()["user_info"]["email"] == "Analyst@example.test"


@pytest.mark.parametrize("claim", ["av", "jti"])
def test_signed_tokens_without_required_session_claim_are_rejected(client, login, seeded_settings, claim):
    claims = jwt.get_unverified_claims(login(client, "analyst")["access_token"])
    claims.pop(claim, None)
    token = jwt.encode(claims, seeded_settings.jwt_secret.get_secret_value(), algorithm="HS256")

    response = client.get(ME, headers=bearer(token))
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_logout_revokes_only_the_current_token_until_it_expires(client, login, isolated_rate_limit_redis):
    first = login(client, "analyst")
    second = login(client, "analyst")
    first_headers = bearer(first["access_token"])
    second_headers = bearer(second["access_token"])
    assert client.post(LOGOUT).status_code == 401
    assert client.get(ME, headers=first_headers).json() == first["user_info"]

    response = client.post(LOGOUT, headers=first_headers)
    assert response.status_code == 204, response.text
    assert response.content == b""
    claims = jwt.get_unverified_claims(first["access_token"])
    other_claims = jwt.get_unverified_claims(second["access_token"])
    assert claims["jti"] != other_claims["jti"]
    assert claims["av"] == other_claims["av"] == 0
    key = f"auth:revoked:{claims['jti']}"
    try:
        assert isolated_rate_limit_redis.expiretime(key) == claims["exp"]
        assert 0 < isolated_rate_limit_redis.ttl(key) <= 420
        assert client.get(ME, headers=first_headers).status_code == 401
        assert client.post(LOGOUT, headers=first_headers).status_code == 401
        assert client.get(ME, headers=second_headers).json() == second["user_info"]
    finally:
        isolated_rate_limit_redis.delete(key)


def test_authenticated_access_fails_closed_when_redis_is_unreachable(client, login, seeded_settings):
    headers = bearer(login(client, "analyst")["access_token"])
    with socket(AF_INET, SOCK_STREAM) as unavailable_endpoint:
        unavailable_endpoint.bind(("127.0.0.1", 0))
        port = unavailable_endpoint.getsockname()[1]
        unavailable_settings = seeded_settings.model_copy(update={"redis_url": f"redis://127.0.0.1:{port}/2"})
        with TestClient(create_app(unavailable_settings)) as disconnected:
            assert disconnected.get(ME, headers=headers).status_code == 503
            assert disconnected.post(LOGOUT, headers=headers).status_code == 503


@pytest.mark.parametrize("password", ["é" * 7 + "a", "é" * 35 + "ab"])
def test_registration_accepts_valid_utf8_byte_limits(client, password):
    credentials = {"email": "byte-limit@example.test", "password": password, "full_name": "Byte limit"}
    registered = client.post(REGISTER, json=credentials)
    assert registered.status_code == 201, registered.text
    signed_in = client.post(LOGIN, json={"email": credentials["email"], "password": password})
    assert signed_in.status_code == 200, signed_in.text
    assert signed_in.json()["user_info"] == registered.json()["user_info"]


def test_cli_provisioning_accepts_an_eight_char_unicode_password(client, database):
    password = "é" * 7 + "a"
    account = RegistrationRequest(email="cli@example.test", password=password, full_name="CLI Admin")
    account_id = create_admin(database, account)
    response = client.post(LOGIN, json={"email": "cli@example.test", "password": password})
    assert response.status_code == 200, response.text
    assert response.json()["user_info"] == {
        "id": account_id, "email": "cli@example.test", "full_name": "CLI Admin", "role": "admin",
    }
    with client.app.state.session_factory() as session:
        assert session.get(User, account_id).password_set_at is not None


def test_password_change_verifies_current_password_and_revokes_existing_sessions(client, login):
    profile = login(client, "analyst")
    headers = bearer(profile["access_token"])
    second_headers = bearer(login(client, "analyst")["access_token"])
    current = "test-fixture-password"
    replacement = "é" * 7 + "a"
    body = {"current_password": current, "new_password": replacement}
    assert client.post(CHANGE_PASSWORD, json=body).status_code == 401
    incorrect = client.post(CHANGE_PASSWORD, headers=headers, json={**body, "current_password": "incorrect"})
    assert incorrect.status_code == 400
    assert client.post(CHANGE_PASSWORD, headers=headers, json={
        "current_password": current, "new_password": current,
    }).status_code == 422
    assert client.get(ME, headers=headers).json() == profile["user_info"]

    changed = client.post(CHANGE_PASSWORD, headers=headers | {"X-Request-ID": "pw-change-ok"}, json=body)
    assert changed.status_code == 204, changed.text
    assert changed.content == b""
    assert client.get(ME, headers=headers).status_code == 401
    assert client.get(ME, headers=second_headers).status_code == 401
    assert client.post(LOGIN, json={"email": "analyst@example.test", "password": current}).status_code == 401
    signed_in = client.post(LOGIN, json={"email": "analyst@example.test", "password": replacement})
    assert signed_in.status_code == 200, signed_in.text
    assert signed_in.json()["user_info"] == profile["user_info"]
    with client.app.state.session_factory() as session:
        user = session.get(User, profile["user_info"]["id"])
        assert user.auth_version == 1
        assert user.hashed_password != replacement
        audit_row = session.scalar(select(AuditLog).where(AuditLog.request_id == "pw-change-ok"))
        assert audit_row is not None and audit_row.action == "auth.change_password"


@pytest.mark.parametrize("password", ["a", "é" * 4, "aaaaaaaa", "é" * 8, "        ", "é" * 37, "abc\x00defgh"])
def test_password_change_rejects_invalid_new_passwords(client, login, password):
    profile = login(client, "analyst")
    headers = bearer(profile["access_token"])
    response = client.post(CHANGE_PASSWORD, headers=headers, json={
        "current_password": "test-fixture-password", "new_password": password,
    })
    assert response.status_code == 422, response.text
    assert response.json()["detail"][0]["location"] == ["body", "new_password"]
    assert client.get(ME, headers=headers).json() == profile["user_info"]


def test_concurrent_password_changes_cannot_both_use_the_same_current_password(client, login):
    profile = login(client, "analyst")
    headers = bearer(profile["access_token"])
    candidates = ["candidate-password-one", "candidate-password-two"]

    def change(candidate):
        return client.post(CHANGE_PASSWORD, headers=headers, json={
            "current_password": "test-fixture-password", "new_password": candidate,
        })

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(change, candidates))

    assert sorted(response.status_code for response in responses) == [204, 401]
    for candidate, response in zip(candidates, responses, strict=True):
        sign_in = client.post(LOGIN, json={"email": "analyst@example.test", "password": candidate})
        assert sign_in.status_code == (200 if response.status_code == 204 else 401)
    with client.app.state.session_factory() as session:
        assert session.get(User, profile["user_info"]["id"]).auth_version == 1


def test_registration_creates_a_member_with_a_reusable_login(client):
    credentials = {"email": " New.User@example.test ", "password": "registration-password", "full_name": " Nguyễn An "}
    assert client.get(REGISTER).json() == {"enabled": True}
    response = client.post(REGISTER, json=credentials)
    assert response.status_code == 201
    account = response.json()
    profile = account["user_info"]
    assert profile == {"id": profile["id"], "email": "new.user@example.test", "full_name": "Nguyễn An", "role": "analyst"}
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
def test_technical_inference_routes_require_auth_and_allow_legacy_members(client, login, method, path, body):
    viewer = login(client, "viewer")["access_token"]

    url = INFERENCE + path
    assert client.request(method, url, json=body).status_code == 401
    assert client.request(method, url, json=body, headers=bearer(viewer)).status_code == 200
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
    assert client.post(url, json=SCORING_INPUT, headers=headers).status_code == 200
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
    assert client.post(url, json=SCORING_INPUT, headers=bearer(viewer["access_token"])).status_code == 200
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
        ("predict", viewer_id, url, 200),
        ("predict", analyst_id, url, 200),
        ("predict", analyst_id, f"{url}/batch", 200),
    ]
    for row, (action, user_id, endpoint, status_code) in zip(rows, expected, strict=True):
        assert (row.action, row.user_id) == (action, user_id)
        payload = json.loads(row.payload)
        expected_keys = {"method", "endpoint", "status_code", "duration_ms"}
        if action == "login":
            expected_keys.add("client_ip")
            assert payload["client_ip"] == "testclient"
        if action == "login" and status_code == 401:
            expected_keys.add("email_sha256_prefix")
            assert payload["email_sha256_prefix"] == "f97ec5c51540"
            assert "analyst@example.test" not in row.payload
            assert "bad" not in row.payload
        assert payload.keys() == expected_keys
        assert payload["method"] == "POST"
        assert payload["endpoint"] == endpoint
        assert payload["status_code"] == status_code
        assert payload["duration_ms"] >= 0
    assert rows[5].request_id == "audit-test"


def test_logout_writes_audit_log_entry(client, login):
    analyst = login(client, "analyst")
    headers = bearer(analyst["access_token"]) | {"X-Request-ID": "logout-audit"}
    res = client.post(LOGOUT, headers=headers)
    assert res.status_code == 204
    with client.app.state.session_factory() as session:
        row = session.scalar(select(AuditLog).where(AuditLog.request_id == "logout-audit"))
        assert row is not None
        assert row.action == "auth.logout"
        assert row.user_id == analyst["user_info"]["id"]


def test_change_password_is_rate_limited_per_user(client, login):
    headers = bearer(login(client, "analyst")["access_token"])
    for _ in range(5):
        res = client.post(CHANGE_PASSWORD, headers=headers, json={
            "current_password": "wrong-password", "new_password": "new-password-123",
        })
        assert res.status_code == 400
    limited = client.post(CHANGE_PASSWORD, headers=headers, json={
        "current_password": "wrong-password", "new_password": "new-password-123",
    })
    assert limited.status_code == 429
    assert 1 <= int(limited.headers["Retry-After"]) <= 60


def test_invite_activation_and_password_reset_lifecycle(client, login):
    admin_headers = bearer(login(client, "admin")["access_token"])
    provisioned = client.post("/api/v1/admin/users", headers=admin_headers, json={
        "email": "invited@example.test", "role": "analyst", "full_name": "Invited Analyst",
    })
    assert provisioned.status_code == 201, provisioned.text
    body = provisioned.json()
    assert body["password_set"] is False
    assert body["invite_delivery"] == "manual_link"
    invite_token = body["invite_token"]
    assert invite_token

    # Unactivated user cannot log in or request password reset token.
    assert client.post(LOGIN, json={"email": "invited@example.test", "password": "anything-here"}).status_code == 401
    unactivated_forgot = client.post(FORGOT_PASSWORD, json={"email": "invited@example.test"})
    assert unactivated_forgot.status_code == 200
    assert unactivated_forgot.json()["debug_reset_token"] is None

    # Activate with invite token -> returns JWT & activates account.
    activated = client.post(ACTIVATE_INVITE, json={
        "token": invite_token, "new_password": "Activated-Password-1",
    })
    assert activated.status_code == 200, activated.text
    assert activated.json()["user_info"]["email"] == "invited@example.test"
    # Token is single-use.
    assert client.post(ACTIVATE_INVITE, json={
        "token": invite_token, "new_password": "Activated-Password-2",
    }).status_code == 400
    assert client.post(ACTIVATE_INVITE, json={
        "token": "not-a-valid-token", "new_password": "Activated-Password-2",
    }).status_code == 400

    # Forgot password returns 200 anti-enumeration for missing & activated users.
    unknown_forgot = client.post(FORGOT_PASSWORD, json={"email": "nobody@example.test"})
    assert unknown_forgot.status_code == 200
    assert unknown_forgot.json()["debug_reset_token"] is None

    forgot = client.post(FORGOT_PASSWORD, json={"email": "invited@example.test"})
    assert forgot.status_code == 200
    reset_token = forgot.json()["debug_reset_token"]
    assert reset_token

    # Same password rejected with 422; valid new password resets with 204 and revokes existing session.
    assert client.post(RESET_PASSWORD, json={
        "token": reset_token, "new_password": "Activated-Password-1",
    }).status_code == 422
    reset_resp = client.post(RESET_PASSWORD, json={
        "token": reset_token, "new_password": "Reset-Password-2",
    })
    assert reset_resp.status_code == 204
    assert client.get(ME, headers=bearer(activated.json()["access_token"])).status_code == 401
    assert client.post(RESET_PASSWORD, json={
        "token": reset_token, "new_password": "Reset-Password-3",
    }).status_code == 400
    assert client.post(LOGIN, json={
        "email": "invited@example.test", "password": "Reset-Password-2",
    }).status_code == 200


def test_forgot_password_hides_debug_token_in_production_and_expired_tokens_fail(client, login):
    analyst = login(client, "analyst")
    client.app.state.settings.env = "production"
    prod_forgot = client.post(FORGOT_PASSWORD, json={"email": "analyst@example.test"})
    assert prod_forgot.status_code == 200
    assert prod_forgot.json()["debug_reset_token"] is None
    client.app.state.settings.env = "test"

    with client.app.state.session_factory.begin() as session:
        token_row = session.scalar(
            select(AccountToken).where(AccountToken.user_id == analyst["user_info"]["id"])
        )
        assert token_row is not None
        token_row.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1)

    forgot2 = client.post(FORGOT_PASSWORD, json={"email": "analyst@example.test"})
    raw_token = forgot2.json()["debug_reset_token"]
    with client.app.state.session_factory.begin() as session:
        row = session.scalar(
            select(AccountToken).where(
                AccountToken.user_id == analyst["user_info"]["id"],
                AccountToken.used_at.is_(None),
            )
        )
        row.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=5)
    assert client.post(RESET_PASSWORD, json={
        "token": raw_token, "new_password": "New-Password-99",
    }).status_code == 400


def test_users_me_profile_patch_and_assignable_includes_legacy_members(client, login):
    viewer = login(client, "viewer")
    analyst = login(client, "analyst")
    viewer_headers = bearer(viewer["access_token"])
    analyst_headers = bearer(analyst["access_token"])

    res = client.patch(USERS_ME, headers=viewer_headers, json={"full_name": "  Updated Viewer  "})
    assert res.status_code == 200, res.text
    assert res.json()["full_name"] == "Updated Viewer"
    assert client.patch(USERS_ME, headers=viewer_headers, json={"role": "admin"}).status_code == 422

    assert client.get(USERS_ASSIGNABLE, headers=viewer_headers).status_code == 200
    assignable = client.get(USERS_ASSIGNABLE, headers=analyst_headers)
    assert assignable.status_code == 200
    roles = {row["role"] for row in assignable.json()}
    assert roles == {"admin", "analyst", "viewer"}


def test_cli_reset_password_updates_password_and_revokes_sessions(client, login, database):
    analyst = login(client, "analyst")
    headers = bearer(analyst["access_token"])
    uid = reset_user_password(database, email="ANALYST@example.test", new_password="CLI-Reset-Password-1")
    assert uid == analyst["user_info"]["id"]
    assert client.get(ME, headers=headers).status_code == 401
    assert client.post(LOGIN, json={
        "email": "analyst@example.test", "password": "CLI-Reset-Password-1",
    }).status_code == 200
