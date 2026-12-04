import hashlib
import secrets
from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.users.models import AccountToken, User
from app.modules.users.schemas import Role


USER_CHANGES_LOCK = "admin_user_changes"


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def user_lock_name(user_id: int) -> str:
    return f"user_change:{user_id}"


def hash_account_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def invalidate_user_tokens(
    session: Session, user_id: int, *, purpose: Literal["invite", "password_reset"] | None = None, now: datetime | None = None,
) -> None:
    timestamp = now or utc_now()
    stmt = update(AccountToken).where(AccountToken.user_id == user_id, AccountToken.used_at.is_(None))
    if purpose is not None:
        stmt = stmt.where(AccountToken.purpose == purpose)
    session.execute(stmt.values(used_at=timestamp))


def issue_account_token(
    session: Session,
    *,
    user_id: int,
    purpose: Literal["invite", "password_reset"],
    expires_at: datetime,
    created_by: int | None = None,
    now: datetime | None = None,
) -> tuple[str, AccountToken]:
    timestamp = now or utc_now()
    invalidate_user_tokens(session, user_id, purpose=purpose, now=timestamp)
    raw_token = secrets.token_urlsafe(32)
    row = AccountToken(
        user_id=user_id,
        purpose=purpose,
        token_hash=hash_account_token(raw_token),
        expires_at=expires_at,
        created_by=created_by,
    )
    session.add(row)
    session.flush()
    return raw_token, row


def add_user(
    session: Session,
    *,
    email: str,
    full_name: str,
    role: Role,
    hashed_password: str,
    password_set_at: datetime | None,
) -> User:
    email_query = select(User.id).where(func.lower(User.email) == email)
    if session.scalar(email_query) is not None:
        raise HTTPException(status_code=409, detail="Email already in use")

    user = User(
        email=email,
        full_name=full_name,
        role=role,
        hashed_password=hashed_password,
        password_set_at=password_set_at,
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        if session.scalar(email_query) is not None:
            raise HTTPException(status_code=409, detail="Email already in use") from None
        raise
    return user
