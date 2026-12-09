from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.modules.admin.schemas import UserCreate, UserPatch
from app.modules.admin.service import AdminService


def service_for(user):
    service = object.__new__(AdminService)
    service.actor_id = 1
    service.session = Mock()
    service.session.get.return_value = user
    service._lock = Mock()
    service._record = Mock()
    return service


def test_admin_creation_is_denied_before_database_or_mail():
    service = service_for(None)
    with pytest.raises(HTTPException) as error:
        service.create_user(UserCreate(email="new@example.test", role="analyst"))
    assert error.value.status_code == 403
    service.session.add.assert_not_called()
    service.session.commit.assert_not_called()


@pytest.mark.parametrize("field", ["full_name", "email"])
def test_admin_patch_rejects_identity_fields_even_with_role(field):
    with pytest.raises(ValidationError):
        UserPatch.model_validate({"role": "analyst", field: "Changed"})


@pytest.mark.parametrize("role", ["viewer", "analyst"])
def test_admin_cannot_demote_self_even_with_another_admin(role):
    user = SimpleNamespace(id=1, role="admin", full_name="Admin", email="admin@example.test", password_set=True,
                           created_at=datetime.now(timezone.utc), is_active=True, auth_version=0)
    service = service_for(user)
    service.session.scalar.return_value = 2
    with pytest.raises(HTTPException) as error:
        service.update_user(1, UserPatch(role=role))
    assert error.value.status_code == 403
    assert (user.role, user.auth_version) == ("admin", 0)
    service._record.assert_not_called()
