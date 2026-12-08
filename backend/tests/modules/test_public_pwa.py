from fastapi import HTTPException
import pytest
from app.api.deps import require_role
from app.modules.users.models import User
from backend.tests.modules.test_portfolio import portfolio


def test_legacy_member_has_member_access_but_never_admin():
    member = User(role="viewer")
    assert require_role("analyst", "admin")(member) is member
    with pytest.raises(HTTPException) as denied:
        require_role("admin")(member)
    assert denied.value.status_code == 403


def test_guest_gets_only_public_aggregate(portfolio):
    client, _ = portfolio
    response = client.get('/api/v1/public/overview')
    assert response.status_code == 200, response.text
    assert set(response.json()) == {'summary', 'trend'}
    assert response.json()['summary']['total_companies'] == 5
    assert response.headers['cache-control'] == 'no-store'
    for path in ['/api/v1/watchlists', '/api/v1/alerts', '/api/v1/companies', '/api/v1/portfolio/summary']:
        assert client.get(path).status_code == 401
