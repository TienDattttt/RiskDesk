from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, NVARCHAR, Identity, false, text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BOOLEAN, TIMESTAMP, Base, utc_timestamp

_UNSET = object()


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'analyst', 'viewer')", name="ck_users_role"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(NVARCHAR(255), unique=True)
    hashed_password: Mapped[str] = mapped_column(NVARCHAR(255))
    full_name: Mapped[str] = mapped_column(NVARCHAR(255))
    role: Mapped[str] = mapped_column(NVARCHAR(50))
    is_active: Mapped[bool] = mapped_column(BOOLEAN, server_default=true())
    auth_version: Mapped[int] = mapped_column(server_default=text("0"))
    password_set_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)
    must_change_password: Mapped[bool] = mapped_column(BOOLEAN, server_default=false())
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())

    def __init__(self, *args, password_set_at: datetime | None | object = _UNSET, **kwargs) -> None:
        if password_set_at is _UNSET:
            kwargs["password_set_at"] = datetime.now(UTC).replace(tzinfo=None)
        else:
            kwargs["password_set_at"] = password_set_at
        super().__init__(*args, **kwargs)

    @property
    def password_set(self) -> bool:
        return self.password_set_at is not None


class AccountToken(Base):
    __tablename__ = "account_tokens"
    __table_args__ = (
        CheckConstraint("purpose IN ('invite', 'password_reset')", name="ck_account_tokens_purpose"),
        Index("ix_account_tokens_user_purpose", "user_id", "purpose", "used_at"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(User.id))
    purpose: Mapped[str] = mapped_column(NVARCHAR(32))
    token_hash: Mapped[str] = mapped_column(NVARCHAR(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP)
    used_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)
    created_by: Mapped[int | None] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
