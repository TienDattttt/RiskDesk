from datetime import datetime

from sqlalchemy import NVARCHAR, ForeignKey, Identity, UniqueConstraint, case, func, literal_column
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TIMESTAMP, Base, json_check, utc_timestamp


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    ticker: Mapped[str] = mapped_column(NVARCHAR(20), unique=True)
    exchange: Mapped[str] = mapped_column(NVARCHAR(10))
    name: Mapped[str] = mapped_column(NVARCHAR(500))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP, server_default=utc_timestamp(), onupdate=utc_timestamp(),
    )


class FinancialFeature(Base):
    __tablename__ = "financial_features"
    __table_args__ = (
        UniqueConstraint("company_id", "fiscal_year", name="uq_financial_features_company_year"),
        json_check("feature_data"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey(Company.id))
    fiscal_year: Mapped[int]
    feature_data: Mapped[str] = mapped_column(NVARCHAR())
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, server_default=utc_timestamp())


def fiscal_exchange(company_exchange=Company.exchange, feature_data=FinancialFeature.feature_data):
    reported = func.json_value(feature_data, literal_column("'$.reported_financials.exchange'"))
    return case(
        (reported.in_((literal_column("'HOSE'"), literal_column("'HNX'"))), reported),
        else_=company_exchange,
    )
