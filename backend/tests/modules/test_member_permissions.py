"""HTTP permission contract for the approved PWA policy, using isolated SQL/Redis."""
import base64
import json
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from backend.tests.conftest import FIXTURE_PASSWORD

from app.db.base import Base
from app.main import create_app
from app.modules.alerts.models import Alert
from app.modules.companies.models import Company
from app.modules.users.models import User


@pytest.fixture
def staging_policy(seeded_settings, database, login):
    existing = set(inspect(database).get_table_names())
    extras = [table for table in Base.metadata.sorted_tables if table.name not in existing]
    Base.metadata.create_all(database, tables=extras)
    settings = seeded_settings.model_copy(update={"env": "staging", "enable_self_registration": True})
    try:
        with TestClient(create_app(settings)) as client:
            assert client.app.state.settings.env == "staging"
            accounts = {role: login(client, role) for role in ("viewer", "analyst", "admin")}
            headers = {role: {"Authorization": "Bearer " + account["access_token"]} for role, account in accounts.items()}
            with client.app.state.session_factory.begin() as session:
                company = Company(ticker="AAA", name="Permission fixture", exchange="HOSE")
                session.add(company)
                session.flush()
                company_id = company.id
            yield client, headers, accounts, company_id
    finally:
        Base.metadata.drop_all(database, tables=extras)


def concrete_path(path):
    def value(match):
        name = match.group(1)
        if "ticker" in name:
            return "AAA"
        if "job" in name or "batch" in name:
            return "00000000-0000-0000-0000-000000000001"
        return "1"
    return re.sub(r"\{([^}]+)\}", value, path)


def test_all_private_api_routes_reject_guest_and_all_admin_routes_reject_members(staging_policy):
    client, headers, _, _ = staging_policy
    overview = client.get("/api/v1/public/overview")
    assert overview.status_code == 200
    assert set(overview.json()) == {"summary", "trend"}
    checked_private = checked_admin = 0
    public_auth = {"/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/auth/forgot-password", "/api/v1/auth/password-reset/verify-otp", "/api/v1/auth/reset-password", "/api/v1/auth/activate-invite"}
    # Recovery must be available before login, but an unknown challenge cannot
    # grant permission to set a password. Authenticated change routes stay private.
    assert client.post("/api/v1/auth/password-reset/verify-otp", json={
        "challenge_id": "unknown-verification-challenge-0001", "otp": "000000",
    }).status_code == 400
    for path, operations in client.app.openapi()["paths"].items():
        if not path.startswith("/api/v1/") or path.startswith("/api/v1/public/") or path in public_auth:
            continue
        for method in operations:
            if method not in {"get", "post", "patch", "delete", "put"}:
                continue
            url = concrete_path(path)
            response = client.request(method, url, json={} if method in {"post", "patch", "put"} else None)
            assert response.status_code == 401, (method, path, response.status_code)
            checked_private += 1
            if path.startswith("/api/v1/admin/"):
                for role in ("viewer", "analyst"):
                    response = client.request(method, url, headers=headers[role], json={} if method in {"post", "patch", "put"} else None)
                    assert response.status_code == 403, (role, method, path, response.status_code)
                checked_admin += 1
    assert checked_private >= 50 and checked_admin >= 10
    assert client.get("/api/v1/admin/users", headers=headers["admin"]).status_code == 200


def test_existing_roles_keep_database_codes_and_have_member_business_access(staging_policy):
    client, headers, accounts, _ = staging_policy
    for role in ("viewer", "analyst", "admin"):
        me = client.get("/api/v1/auth/me", headers=headers[role])
        assert me.status_code == 200 and me.json()["role"] == role
        for path in ["/api/v1/companies", "/api/v1/portfolio/summary", "/api/v1/analytics/market", "/api/v1/watchlists", "/api/v1/alerts", "/api/v1/alerts/rules", "/api/v1/reports", "/api/v1/screening/views", "/api/v1/bankruptcy/assessments", "/api/v1/inference/model-info"]:
            result = client.get(path, headers=headers[role])
            assert result.status_code == 200, (role, path, result.status_code, result.text[:120])
        watchlist = client.post("/api/v1/watchlists", headers=headers[role], json={"name": "Member " + role})
        assert watchlist.status_code == 201
        assert watchlist.json()["owner_id"] == accounts[role]["user_info"]["id"]
    with client.app.state.session_factory() as session:
        assert {session.get(User, account["user_info"]["id"]).role for account in accounts.values()} == {"viewer", "analyst", "admin"}


def test_registration_and_profile_cannot_choose_privileged_role_or_owner(staging_policy):
    client, headers, _, _ = staging_policy
    payload = {"email": "new-member@permission.test", "full_name": "New member", "password": "Member-Password-2026"}
    for extra in [{"role": "admin"}, {"role": "viewer"}, {"is_admin": True}, {"is_active": True}]:
        assert client.post("/api/v1/auth/register", json={**payload, **extra}).status_code == 422
    result = client.post("/api/v1/auth/register", json=payload)
    assert result.status_code == 201 and result.json()["user_info"]["role"] == "analyst"
    member = {"Authorization": "Bearer " + result.json()["access_token"]}
    assert client.get("/api/v1/admin/users", headers=member).status_code == 403
    for role in ("viewer", "analyst"):
        for body in [{"role": "admin"}, {"id": 1}, {"is_active": True}, {"auth_version": 0}]:
            assert client.patch("/api/v1/users/me", headers=headers[role], json=body).status_code == 422
        assert client.post("/api/v1/watchlists", headers=headers[role], json={"name": "Injected owner", "owner_id": 1}).status_code == 422


def test_other_users_data_is_hidden_but_explicit_assignee_access_is_preserved(staging_policy):
    client, headers, accounts, company_id = staging_policy
    owner = headers["analyst"]
    created = client.post("/api/v1/watchlists", headers=owner, json={"name": "Private list"})
    assert created.status_code == 201
    path = "/api/v1/watchlists/" + str(created.json()["id"])
    assert client.post(path + "/items", headers=owner, json={"ticker": "AAA"}).status_code == 201
    rule = client.post("/api/v1/alerts/rules", headers=owner, json={"name": "Private rule", "rule_type": "score_threshold", "config": {"threshold": 0.5}, "scope": {"watchlist_id": created.json()["id"]}})
    assert rule.status_code == 201
    view = client.post("/api/v1/screening/views", headers=owner, json={"name": "Private filter", "filters": {"year": 2025, "conditions": {}, "exchange": "HOSE"}})
    assert view.status_code == 201
    with client.app.state.session_factory.begin() as session:
        alert = Alert(rule_id=rule.json()["id"], company_id=company_id, severity="info", payload="{}")
        session.add(alert)
        session.flush()
        alert_id = alert.id
    for role in ("viewer", "admin"):
        other = headers[role]
        for method, url, body in [("GET", path, None), ("PATCH", path, {"name": "Hijack"}), ("DELETE", path, None), ("POST", path + "/items", {"ticker": "AAA"}), ("PATCH", "/api/v1/alerts/rules/" + str(rule.json()["id"]), {"name": "Hijack"}), ("GET", "/api/v1/screening/views/" + str(view.json()["id"]) + "/run", None), ("DELETE", "/api/v1/screening/views/" + str(view.json()["id"]), None), ("PATCH", f"/api/v1/alerts/{alert_id}/read", None)]:
            response = client.request(method, url, headers=other, json=body)
            assert response.status_code == 404, (role, method, url, response.status_code)
        assert client.get("/api/v1/watchlists", headers=other).json() == []
        assert client.get("/api/v1/screening/views", headers=other).json() == []
        assert client.get("/api/v1/alerts", headers=other).json()["items"] == []
    item = path + "/items/" + str(company_id)
    assert client.patch(item, headers=owner, json={"assigned_to": accounts["viewer"]["user_info"]["id"]}).status_code == 200
    assert client.patch(item, headers=headers["viewer"], json={"note": "Assigned task"}).status_code == 200
    assert client.patch(item, headers=headers["viewer"], json={"assigned_to": None}).status_code == 403
    assert client.get(path, headers=headers["viewer"]).status_code == 404


def test_jwt_tampering_spoofed_headers_and_inactive_sessions_cannot_elevate(staging_policy):
    client, headers, accounts, _ = staging_policy
    token = accounts["viewer"]["access_token"]
    parts = token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    claims.update({"role": "admin", "sub": str(accounts["admin"]["user_info"]["id"])})
    parts[1] = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    assert client.get("/api/v1/admin/users", headers={"Authorization": "Bearer " + ".".join(parts)}).status_code == 401
    assert client.get("/api/v1/admin/users", headers={**headers["viewer"], "X-Role": "admin", "X-User-ID": str(accounts["admin"]["user_info"]["id"])}).status_code == 403
    for role in ("viewer", "analyst", "admin"):
        with client.app.state.session_factory.begin() as session:
            session.get(User, accounts[role]["user_info"]["id"]).is_active = False
        assert client.get("/api/v1/auth/me", headers=headers[role]).status_code == 401
    assert client.get("/api/v1/watchlists", headers={"Authorization": "Bearer invalid-token"}).status_code == 401


def test_release_auth_workflow_keeps_real_legacy_codes_and_new_member_signup(staging_policy):
    from functools import partial
    from backend.tests.real_data_e2e import ADMIN_EMAIL, Http, seed_legacy_invitation, verify_auth
    client, _, accounts, _ = staging_policy
    with client.app.state.session_factory.begin() as session:
        session.get(User, accounts["admin"]["user_info"]["id"]).email = ADMIN_EMAIL
    # Existing release workflow uses test-only invite tokens; no SMTP or external service is used.
    client.app.state.settings.env = "test"
    try:
        seed = partial(seed_legacy_invitation, session_factory=client.app.state.session_factory)
        tokens, ids = verify_auth(Http(client, seed_invitation=seed), FIXTURE_PASSWORD)
        assert len(set(ids.values())) == 3
        for role in ("viewer", "analyst", "admin"):
            response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + tokens[role]})
            assert response.json()["role"] == role
    finally:
        client.app.state.settings.env = "staging"
