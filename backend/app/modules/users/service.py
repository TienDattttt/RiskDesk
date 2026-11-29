from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.users.models import User
from app.modules.users.schemas import Role


USER_CHANGES_LOCK = "admin_user_changes"


def add_user(
    session: Session, *, email: str, full_name: str, role: Role, hashed_password: str,
) -> User:
    email_query = select(User.id).where(func.lower(User.email) == email)
    if session.scalar(email_query) is not None:
        raise HTTPException(status_code=409, detail="Email already in use")

    user = User(email=email, full_name=full_name, role=role, hashed_password=hashed_password)
    session.add(user)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        if session.scalar(email_query) is not None:
            raise HTTPException(status_code=409, detail="Email already in use") from None
        raise
    return user
