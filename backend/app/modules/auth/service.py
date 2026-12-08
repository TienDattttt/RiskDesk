from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import unauthorized
from app.core.config import Settings
from app.core.mailer import send_password_reset_email
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import acquire_transaction_lock
from app.modules.auth.schemas import (
    ActivateInviteRequest,
    ChangePasswordRequest,
    RegistrationRequest,
    ResetPasswordRequest,
)
from app.modules.users.models import AccountToken, User
from app.modules.users.schemas import normalize_email
from app.modules.users.service import (
    USER_CHANGES_LOCK,
    add_user,
    hash_account_token,
    invalidate_user_tokens,
    issue_account_token,
    user_lock_name,
    utc_now,
)


class AuthService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    def authenticate(self, email: str, password: str) -> User | None:
        try:
            normalized = normalize_email(email)
        except ValueError:
            normalized = None
        user = self.session.scalar(select(User).where(func.lower(User.email) == normalized)) if normalized else None
        hash_to_check = user.hashed_password if (user is not None and user.password_set_at is not None) else None
        valid_password = verify_password(password, hash_to_check)
        if user is None or not user.is_active or user.password_set_at is None or not valid_password:
            return None
        return user

    def create_access_token(self, user: User) -> str:
        return create_access_token(str(user.id), self.settings, auth_version=user.auth_version)

    def register_viewer(self, registration: RegistrationRequest) -> User:
        hashed = hash_password(registration.password.get_secret_value())
        if not acquire_transaction_lock(self.session, USER_CHANGES_LOCK):
            raise HTTPException(status_code=503, detail="Another account change is in progress")
        return add_user(
            self.session,
            email=registration.email,
            full_name=registration.full_name,
            role="analyst",
            hashed_password=hashed,
            password_set_at=utc_now(),
        )

    def change_password(self, user: User, body: ChangePasswordRequest) -> None:
        current_secret = body.current_password.get_secret_value()
        new_secret = body.new_password.get_secret_value()
        if new_secret == current_secret:
            raise HTTPException(status_code=422, detail="New password must differ from current password")

        auth_version = user.auth_version
        if user.password_set_at is None or not verify_password(current_secret, user.hashed_password):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        new_hash = hash_password(new_secret)

        if not acquire_transaction_lock(self.session, user_lock_name(user.id)):
            raise HTTPException(status_code=503, detail="Another account change is in progress")
        account = self.session.get(User, user.id, populate_existing=True)
        if account is None or not account.is_active or account.auth_version != auth_version:
            raise unauthorized()
        account.hashed_password = new_hash
        account.password_set_at = utc_now()
        account.must_change_password = False
        account.auth_version += 1

    def activate_invite(self, body: ActivateInviteRequest) -> User:
        new_hash = hash_password(body.new_password.get_secret_value())
        token_digest = hash_account_token(body.token)
        token_row = self.session.scalar(
            select(AccountToken).where(
                AccountToken.token_hash == token_digest,
                AccountToken.purpose == "invite",
            )
        )
        if token_row is None:
            raise HTTPException(status_code=400, detail="Invalid or expired activation token")

        if not acquire_transaction_lock(self.session, user_lock_name(token_row.user_id)):
            raise HTTPException(status_code=503, detail="Another account change is in progress")
        token_row = self.session.get(AccountToken, token_row.id, populate_existing=True)
        user = self.session.get(User, token_row.user_id, populate_existing=True) if token_row is not None else None
        now = utc_now()
        if (
            token_row is None
            or token_row.used_at is not None
            or token_row.expires_at <= now
            or user is None
            or not user.is_active
            or user.password_set_at is not None
        ):
            raise HTTPException(status_code=400, detail="Invalid or expired activation token")

        user.hashed_password = new_hash
        user.password_set_at = now
        user.must_change_password = False
        user.auth_version += 1
        token_row.used_at = now
        invalidate_user_tokens(self.session, user.id, purpose="invite", now=now)
        return user

    def request_password_reset(self, email: str) -> tuple[int | None, str | None]:
        user = self.session.scalar(select(User).where(func.lower(User.email) == email))
        if user is None or not user.is_active or user.password_set_at is None:
            return None, None

        if not acquire_transaction_lock(self.session, user_lock_name(user.id)):
            raise HTTPException(status_code=503, detail="Another account change is in progress")
        user = self.session.get(User, user.id, populate_existing=True)
        if user is None or not user.is_active or user.password_set_at is None:
            return None, None

        now = utc_now()
        expires_at = now + timedelta(minutes=self.settings.password_reset_token_expire_minutes)
        raw_token, _ = issue_account_token(
            self.session,
            user_id=user.id,
            purpose="password_reset",
            expires_at=expires_at,
            now=now,
        )
        self.session.commit()

        sent = send_password_reset_email(
            self.settings,
            to_email=user.email,
            full_name=user.full_name,
            token=raw_token,
            expires_at=expires_at,
        )
        debug_token = raw_token if (not sent and self.settings.env in ("development", "test")) else None
        return user.id, debug_token

    def reset_password(self, body: ResetPasswordRequest) -> int:
        token_digest = hash_account_token(body.token)
        token_row = self.session.scalar(
            select(AccountToken).where(
                AccountToken.token_hash == token_digest,
                AccountToken.purpose == "password_reset",
            )
        )
        now = utc_now()
        user = self.session.get(User, token_row.user_id) if token_row is not None else None
        if (
            token_row is None
            or token_row.used_at is not None
            or token_row.expires_at <= now
            or user is None
            or not user.is_active
            or user.password_set_at is None
        ):
            raise HTTPException(status_code=400, detail="Invalid or expired password reset token")

        new_secret = body.new_password.get_secret_value()
        original_hash = user.hashed_password
        if verify_password(new_secret, original_hash):
            raise HTTPException(status_code=422, detail="New password must differ from current password")
        new_hash = hash_password(new_secret)

        if not acquire_transaction_lock(self.session, user_lock_name(user.id)):
            raise HTTPException(status_code=503, detail="Another account change is in progress")
        token_row = self.session.get(AccountToken, token_row.id, populate_existing=True)
        user = self.session.get(User, token_row.user_id, populate_existing=True) if token_row is not None else None
        now = utc_now()
        if (
            token_row is None
            or token_row.used_at is not None
            or token_row.expires_at <= now
            or user is None
            or not user.is_active
            or user.password_set_at is None
        ):
            raise HTTPException(status_code=400, detail="Invalid or expired password reset token")
        if user.hashed_password != original_hash and verify_password(new_secret, user.hashed_password):
            raise HTTPException(status_code=422, detail="New password must differ from current password")

        user.hashed_password = new_hash
        user.password_set_at = now
        user.must_change_password = False
        user.auth_version += 1
        token_row.used_at = now
        invalidate_user_tokens(self.session, user.id, purpose="password_reset", now=now)
        return user.id
