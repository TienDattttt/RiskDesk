from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import unauthorized
from app.core.config import Settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import acquire_transaction_lock
from app.modules.auth.otp import PasswordOtpStore, invalid_otp
from app.modules.auth.schemas import (
    ActivateInviteRequest,
    RegistrationRequest,
)
from app.modules.users.models import AccountToken, User
from app.modules.users.schemas import normalize_email
from app.modules.users.service import (
    USER_CHANGES_LOCK,
    add_user,
    hash_account_token,
    invalidate_user_tokens,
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

    def request_password_otp(self, store: PasswordOtpStore, *, email: str,
                             user: User | None = None, binding: str = ""):
        purpose = "change_password" if user is not None else "password_reset"
        account = user or self.session.scalar(select(User).where(func.lower(User.email) == email))
        eligible = account is not None and account.is_active and account.password_set_at is not None
        challenge, otp, expires_in, resend_after = store.issue(email=email, user_id=account.id if eligible else None,
                                     auth_version=account.auth_version if eligible else 0,
                                     purpose=purpose, binding=binding, include_ttl=True)
        delivery = None
        if eligible and otp is not None:
            delivery = dict(to_email=account.email, full_name=account.full_name, otp=otp,
                            purpose="password_change" if purpose == "change_password" else purpose)
        return challenge, delivery, expires_in, resend_after

    def complete_password_otp(self, store: PasswordOtpStore, body, *, user: User | None = None,
                              binding: str = "") -> int:
        purpose = "change_password" if user is not None else "password_reset"
        grant = body.verification_token.get_secret_value()
        data = store.peek_grant(grant, purpose=purpose, binding=binding)
        if user is not None and data['user_id'] != user.id:
            raise invalid_otp()
        if not acquire_transaction_lock(self.session, user_lock_name(data['user_id'])):
            raise HTTPException(status_code=503, detail="Another account change is in progress")
        account = self.session.get(User, data['user_id'], populate_existing=True)
        if (account is None or not account.is_active or account.password_set_at is None
                or account.auth_version != data['auth_version']):
            raise invalid_otp()
        new_secret = body.new_password.get_secret_value()
        if verify_password(new_secret, account.hashed_password):
            raise HTTPException(status_code=422, detail="New password must differ from current password")
        new_hash = hash_password(new_secret)
        store.consume_grant(grant, data)
        now = utc_now()
        account.hashed_password = new_hash
        account.password_set_at = now
        account.must_change_password = False
        account.auth_version += 1
        invalidate_user_tokens(self.session, account.id, purpose="password_reset", now=now)
        return account.id
