import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.db.create_admin import create_admin
from app.modules.audit.models import AuditLog
from app.modules.auth.schemas import RegistrationRequest
from app.modules.users.models import User


def test_create_admin_requires_explicit_account_and_never_overwrites(database):
    User.__table__.create(database)
    AuditLog.__table__.create(database)
    try:
        account = RegistrationRequest(
            email="Operator@example.test", full_name="Release operator", password="explicit-test-password",
        )
        create_admin(database, account)
        with pytest.raises(HTTPException, match="Email already in use"):
            create_admin(database, account.model_copy(update={"full_name": "Replacement"}))
        with Session(database) as session:
            user = session.scalars(select(User)).one()
            assert (user.email, user.full_name, user.role) == ("operator@example.test", "Release operator", "admin")
            assert verify_password("explicit-test-password", user.hashed_password)
    finally:
        AuditLog.__table__.drop(database)
        User.__table__.drop(database)
