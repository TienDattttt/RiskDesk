from datetime import datetime

from sqlalchemy import Float, ForeignKey, Identity, Index, NVARCHAR, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BOOLEAN, TIMESTAMP, Base, json_check, utc_timestamp
from app.modules.users.models import User


class BankruptcyAssessment(Base):
    __tablename__ = "bankruptcy_assessments"
    __table_args__ = (
        Index("ix_bankruptcy_assessments_user_created", "user_id", "created_at"),
        json_check("features_json"),
        json_check("contributions_json"),
        json_check("data_warnings_json", nullable=True),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(User.id))
    display_name: Mapped[str] = mapped_column(NVARCHAR(120), server_default="")
    report_year: Mapped[int]
    target_year: Mapped[int]
    market: Mapped[str] = mapped_column(NVARCHAR(16), server_default="US")
    input_unit: Mapped[str] = mapped_column(NVARCHAR(32), server_default="dataset_native")
    model_version: Mapped[str] = mapped_column(NVARCHAR(50))
    artifact_sha256: Mapped[str] = mapped_column(NVARCHAR(64))
    score: Mapped[float] = mapped_column(Float(53))
    prediction: Mapped[bool] = mapped_column(BOOLEAN)
    threshold_used: Mapped[float] = mapped_column(Float(53))
    altman_z: Mapped[float | None] = mapped_column(Float(53))
    altman_zone: Mapped[str | None] = mapped_column(NVARCHAR(20))
    calibrated: Mapped[bool] = mapped_column(BOOLEAN, server_default=false())
    base_value: Mapped[float | None] = mapped_column(Float(53))
    explanation_space: Mapped[str | None] = mapped_column(NVARCHAR(32))
    features_json: Mapped[str] = mapped_column(NVARCHAR())
    contributions_json: Mapped[str] = mapped_column(NVARCHAR())
    data_warnings_json: Mapped[str | None] = mapped_column(NVARCHAR())
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
