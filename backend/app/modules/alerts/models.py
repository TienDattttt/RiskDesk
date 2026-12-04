from datetime import datetime

from sqlalchemy import NVARCHAR, ForeignKey, Identity, Index, false, text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BOOLEAN, TIMESTAMP, Base, json_check, utc_timestamp
from app.modules.companies.models import Company
from app.modules.users.models import User
from app.modules.watchlist.models import Watchlist


class AlertRule(Base):
    __tablename__ = "alert_rules"
    __table_args__ = (json_check("config"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(NVARCHAR(255))
    rule_type: Mapped[str] = mapped_column(NVARCHAR(50))
    config: Mapped[str] = mapped_column(NVARCHAR())
    owner_id: Mapped[int] = mapped_column(ForeignKey(User.id))
    watchlist_id: Mapped[int | None] = mapped_column(ForeignKey(Watchlist.id))
    is_active: Mapped[bool] = mapped_column(BOOLEAN, server_default=true())
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
    deleted_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        json_check("payload"),
        Index(
            "ux_alerts_batch_rule_company", "batch_id", "rule_id", "company_id", unique=True,
            mssql_where=text("batch_id IS NOT NULL"), sqlite_where=text("batch_id IS NOT NULL"),
        ),
        Index("ix_alerts_inbox", "rule_id", "triggered_at"),
        Index("ix_alerts_assignee", "assigned_to", "triggered_at"),
        Index("ix_alerts_company", "company_id"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey(AlertRule.id))
    company_id: Mapped[int] = mapped_column(ForeignKey(Company.id))
    triggered_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
    severity: Mapped[str] = mapped_column(NVARCHAR(20))
    payload: Mapped[str] = mapped_column(NVARCHAR())
    batch_id: Mapped[str | None] = mapped_column(NVARCHAR(36))
    trigger_fingerprint: Mapped[str | None] = mapped_column(NVARCHAR(128))
    is_read: Mapped[bool] = mapped_column(BOOLEAN, server_default=false())
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey(User.id))
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey(User.id))
    acknowledged_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)
