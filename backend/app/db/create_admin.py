"""Provision an administrator with credentials supplied by the operator."""

import argparse
import json
import sys
from getpass import getpass

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import acquire_transaction_lock, create_database_engine
from app.modules.audit.models import AuditLog
from app.modules.auth.schemas import RegistrationRequest
from app.modules.users.service import USER_CHANGES_LOCK, add_user, utc_now


def create_admin(engine: Engine, account: RegistrationRequest) -> int:
    hashed = hash_password(account.password.get_secret_value())
    with Session(engine) as session, session.begin():
        if not acquire_transaction_lock(session, USER_CHANGES_LOCK):
            raise RuntimeError("Another account change is in progress")
        user = add_user(
            session,
            email=account.email,
            full_name=account.full_name,
            role="admin",
            hashed_password=hashed,
            password_set_at=utc_now(),
        )
        session.add(AuditLog(
            user_id=user.id, action="admin.user.provision", entity_type="user", entity_id=str(user.id),
            payload=json.dumps({"email": account.email, "role": "admin"}),
        ))
        return user.id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("Run this command in a terminal to enter the password privately")
    password = getpass("Administrator password: ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match")
    try:
        account = RegistrationRequest(email=args.email, full_name=args.name, password=password)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors(include_input=False))
        parser.error(details)
    engine = create_database_engine(get_settings().database_url, pooled=False)
    try:
        user_id = create_admin(engine, account)
    except (HTTPException, RuntimeError) as exc:
        parser.exit(1, f"Could not provision administrator: {getattr(exc, 'detail', str(exc))}\n")
    finally:
        engine.dispose()
    print(f"Administrator created (user ID {user_id})")


if __name__ == "__main__":
    main()
