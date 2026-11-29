from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import acquire_transaction_lock
from app.modules.auth.schemas import RegistrationRequest
from app.modules.users.models import User
from app.modules.users.service import USER_CHANGES_LOCK, add_user


class AuthService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    def authenticate(self, email: str, password: str) -> User | None:
        user = self.session.scalar(select(User).where(User.email == email))
        valid_password = verify_password(password, user.hashed_password if user else None)
        if user is None or not user.is_active or not valid_password:
            return None
        return user

    def create_access_token(self, user: User) -> str:
        return create_access_token(str(user.id), self.settings, auth_version=user.auth_version)

    def register_viewer(self, registration: RegistrationRequest) -> User:
        hashed = hash_password(registration.password.get_secret_value())
        if not acquire_transaction_lock(self.session, USER_CHANGES_LOCK):
            raise HTTPException(status_code=503, detail="Another account change is in progress")
        return add_user(
            self.session, email=registration.email, full_name=registration.full_name, role="viewer", hashed_password=hashed,
        )
