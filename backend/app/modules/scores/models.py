from datetime import datetime

from sqlalchemy import NVARCHAR, Float, ForeignKey, Identity, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BOOLEAN, TIMESTAMP, Base, json_check, utc_timestamp
from app.modules.companies.models import Company


class Score(Base):
    __tablename__ = "scores"
    __table_args__ = (
        UniqueConstraint("company_id", "fiscal_year", "model_version", name="uq_scores_company_year_model"),
        Index("ix_scores_year_model_score", "fiscal_year", "model_version", "score"),
        json_check("breakdown", nullable=True),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey(Company.id))
    fiscal_year: Mapped[int]
    score: Mapped[float] = mapped_column(Float(53))
    prediction: Mapped[bool] = mapped_column(BOOLEAN)
    threshold: Mapped[float] = mapped_column(Float(53))
    model_version: Mapped[str] = mapped_column(NVARCHAR(50))
    breakdown: Mapped[str | None] = mapped_column(NVARCHAR())
    scored_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
