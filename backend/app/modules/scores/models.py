from datetime import datetime

from sqlalchemy import CheckConstraint, NVARCHAR, Float, ForeignKey, Identity, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BOOLEAN, TIMESTAMP, Base, json_check, utc_timestamp
from app.modules.companies.models import Company


class Score(Base):
    __tablename__ = "scores"
    __table_args__ = (
        UniqueConstraint("company_id", "fiscal_year", "model_version", name="uq_scores_company_year_model"),
        Index("ix_scores_year_model_score", "fiscal_year", "model_version", "score"),
        Index("ix_scores_version_year_company", "model_version", "fiscal_year", "company_id"),
        Index("ix_scores_company_year_scored_at", "company_id", "fiscal_year", "scored_at"),
        CheckConstraint("run_purpose IN ('production', 'shadow')", name="ck_scores_run_purpose"),
        json_check("breakdown", nullable=True),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey(Company.id))
    fiscal_year: Mapped[int]
    score: Mapped[float] = mapped_column(Float(53))
    prediction: Mapped[bool] = mapped_column(BOOLEAN)
    threshold: Mapped[float] = mapped_column(Float(53))
    model_version: Mapped[str] = mapped_column(NVARCHAR(50))
    run_purpose: Mapped[str] = mapped_column(NVARCHAR(20), server_default="production")
    current_interest_shortfall: Mapped[bool | None] = mapped_column(BOOLEAN)
    breakdown: Mapped[str | None] = mapped_column(NVARCHAR())
    scored_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())


class ScoreRevision(Base):
    __tablename__ = "score_revisions"
    __table_args__ = (
        Index("ix_score_revisions_lookup", "company_id", "fiscal_year", "model_version", "superseded_at"),
        CheckConstraint("run_purpose IN ('production', 'shadow')", name="ck_score_revisions_run_purpose"),
        json_check("breakdown", nullable=True),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey(Company.id))
    fiscal_year: Mapped[int]
    model_version: Mapped[str] = mapped_column(NVARCHAR(50))
    run_purpose: Mapped[str] = mapped_column(NVARCHAR(20), server_default="production")
    score: Mapped[float] = mapped_column(Float(53))
    prediction: Mapped[bool] = mapped_column(BOOLEAN)
    threshold: Mapped[float] = mapped_column(Float(53))
    current_interest_shortfall: Mapped[bool | None] = mapped_column(BOOLEAN)
    breakdown: Mapped[str | None] = mapped_column(NVARCHAR())
    scored_at: Mapped[datetime] = mapped_column(TIMESTAMP)
    superseded_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
    batch_id: Mapped[str | None] = mapped_column(NVARCHAR(36))
