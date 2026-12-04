from datetime import datetime

from sqlalchemy import Index, NVARCHAR, ForeignKey, Identity
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BIGINT_ID, TIMESTAMP, Base, json_check, utc_timestamp
from app.modules.users.models import User


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        json_check("payload", nullable=True),
        Index("ix_audit_logs_created", "created_at", "id"),
        Index("ix_audit_logs_action_entity", "action", "entity_id"),
        Index("ix_audit_logs_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BIGINT_ID, Identity(), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey(User.id))
    action: Mapped[str] = mapped_column(NVARCHAR(100))
    entity_type: Mapped[str] = mapped_column(NVARCHAR(100))
    entity_id: Mapped[str | None] = mapped_column(NVARCHAR(255))
    payload: Mapped[str | None] = mapped_column(NVARCHAR())
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
    request_id: Mapped[str | None] = mapped_column(NVARCHAR(128))
