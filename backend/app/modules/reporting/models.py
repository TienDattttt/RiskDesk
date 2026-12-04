from datetime import datetime

from sqlalchemy import Index, NVARCHAR, ForeignKey, Identity
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TIMESTAMP, Base, json_check, utc_timestamp
from app.modules.companies.models import Company
from app.modules.users.models import User


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (
        json_check("details", nullable=True),
        Index("ix_reports_owner_created", "generated_by", "created_at"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    report_type: Mapped[str] = mapped_column(NVARCHAR(50))
    company_id: Mapped[int | None] = mapped_column(ForeignKey(Company.id))
    generated_by: Mapped[int] = mapped_column(ForeignKey(User.id))
    file_path: Mapped[str] = mapped_column(NVARCHAR(2048))
    model_version: Mapped[str] = mapped_column(NVARCHAR())
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
    details: Mapped[str | None] = mapped_column(NVARCHAR())
