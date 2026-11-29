from datetime import datetime

from sqlalchemy import NVARCHAR, Identity, text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BOOLEAN, TIMESTAMP, Base, utc_timestamp


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(NVARCHAR(255), unique=True)
    hashed_password: Mapped[str] = mapped_column(NVARCHAR(255))
    full_name: Mapped[str] = mapped_column(NVARCHAR(255))
    role: Mapped[str] = mapped_column(NVARCHAR(50))
    is_active: Mapped[bool] = mapped_column(BOOLEAN, server_default=true())
    auth_version: Mapped[int] = mapped_column(server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
