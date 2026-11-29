from datetime import datetime

from sqlalchemy import NVARCHAR, Float, ForeignKey, Identity
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TIMESTAMP, Base, json_check
from app.modules.users.models import User


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (json_check("metrics"), json_check("feature_names"))

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    version: Mapped[str] = mapped_column(NVARCHAR(50), unique=True)
    stage: Mapped[str] = mapped_column(NVARCHAR(20))
    artifact_path: Mapped[str] = mapped_column(NVARCHAR(2048))
    artifact_sha256: Mapped[str | None] = mapped_column(NVARCHAR(64))
    metrics: Mapped[str] = mapped_column(NVARCHAR())
    feature_names: Mapped[str] = mapped_column(NVARCHAR())
    threshold: Mapped[float] = mapped_column(Float(53))
    trained_at: Mapped[datetime] = mapped_column(TIMESTAMP)
    promoted_at: Mapped[datetime | None] = mapped_column(TIMESTAMP)
    promoted_by: Mapped[int | None] = mapped_column(ForeignKey(User.id))
