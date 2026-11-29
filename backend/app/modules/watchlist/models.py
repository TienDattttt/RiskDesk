from datetime import datetime

from sqlalchemy import NVARCHAR, ForeignKey, Identity, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BOOLEAN, TIMESTAMP, Base, json_check, utc_timestamp
from app.modules.companies.models import Company
from app.modules.users.models import User


class Watchlist(Base):
    __tablename__ = "watchlists"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(NVARCHAR(255))
    description: Mapped[str | None] = mapped_column(NVARCHAR())
    owner_id: Mapped[int] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
    is_active: Mapped[bool] = mapped_column(BOOLEAN, server_default=true())


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"
    __table_args__ = (
        UniqueConstraint("watchlist_id", "company_id", name="uq_watchlist_items_watchlist_company"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    watchlist_id: Mapped[int] = mapped_column(ForeignKey(Watchlist.id))
    company_id: Mapped[int] = mapped_column(ForeignKey(Company.id))
    note: Mapped[str | None] = mapped_column(NVARCHAR())
    status: Mapped[str] = mapped_column(NVARCHAR(50))
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey(User.id))
    added_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP, server_default=utc_timestamp(), onupdate=utc_timestamp(),
    )


class WatchlistView(Base):
    __tablename__ = "watchlist_views"
    __table_args__ = (json_check("score_snapshot"),)

    watchlist_id: Mapped[int] = mapped_column(ForeignKey(Watchlist.id), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(User.id), primary_key=True)
    last_viewed_at: Mapped[datetime] = mapped_column(TIMESTAMP)
    score_snapshot: Mapped[str] = mapped_column(NVARCHAR())
