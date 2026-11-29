from datetime import datetime

from sqlalchemy import NVARCHAR, ForeignKey, Identity
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TIMESTAMP, Base, json_check, utc_timestamp
from app.modules.users.models import User


class ScreeningView(Base):
    __tablename__ = "screening_views"
    __table_args__ = (json_check("filters"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(NVARCHAR(255))
    filters: Mapped[str] = mapped_column(NVARCHAR())
    owner_id: Mapped[int] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
