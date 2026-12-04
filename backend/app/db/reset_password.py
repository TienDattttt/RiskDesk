"""Emergency CLI to reset a user's password and revoke active sessions."""

import argparse
import json
import sys
from getpass import getpass

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import acquire_transaction_lock, create_database_engine
from app.modules.audit.models import AuditLog
from app.modules.users.models import User
from app.modules.users.schemas import Email, Password
from app.modules.users.service import invalidate_user_tokens, user_lock_name, utc_now


class PasswordResetCliInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    new_password: Password


def reset_user_password(engine: Engine, *, email: str, new_password: str) -> int:
    try:
        validated = PasswordResetCliInput(email=email, new_password=new_password)
    except ValidationError as exc:
        raise ValueError("; ".join(err["msg"] for err in exc.errors(include_input=False))) from exc

    hashed = hash_password(validated.new_password.get_secret_value())
    with Session(engine) as session, session.begin():
        user = session.scalar(select(User).where(func.lower(User.email) == validated.email))
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        if not acquire_transaction_lock(session, user_lock_name(user.id)):
            raise RuntimeError("Another account change is in progress")
        user = session.get(User, user.id, populate_existing=True)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        if not user.is_active:
            raise HTTPException(status_code=409, detail="Cannot reset password for an inactive user")

        now = utc_now()
        user.hashed_password = hashed
        user.password_set_at = now
        user.must_change_password = False
        user.auth_version += 1
        invalidate_user_tokens(session, user.id, now=now)
        session.add(AuditLog(
            user_id=user.id,
            action="cli.user.reset_password",
            entity_type="user",
            entity_id=str(user.id),
            payload=json.dumps({"email": user.email}),
        ))
        return user.id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("Run this command in a terminal to enter the password privately")
    password = getpass("New password: ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match")
    engine = create_database_engine(get_settings().database_url, pooled=False)
    try:
        user_id = reset_user_password(engine, email=args.email, new_password=password)
    except (HTTPException, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Could not reset password: {getattr(exc, 'detail', str(exc))}\n")
    finally:
        engine.dispose()
    print(f"Password reset for user ID {user_id}")


if __name__ == "__main__":
    main()
