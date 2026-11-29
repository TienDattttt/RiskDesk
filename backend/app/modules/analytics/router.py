from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.api.deps import DBSession, require_role
from app.modules.analytics.schemas import CompanyAnalytics, MarketAnalytics
from app.modules.analytics.service import company_analytics, market_analytics
from app.modules.watchlist.schemas import Ticker


router = APIRouter(
    prefix="/api/v1/analytics", tags=["analytics"],
    dependencies=[Depends(require_role("viewer", "analyst", "admin"))],
)

FiscalYear = Annotated[int | None, Query(ge=1, le=9999)]
Years = Annotated[int, Query(ge=2, le=20)]


@router.get("/market")
def market(
    session: DBSession,
    year: FiscalYear = None,
    years: Years = 8,
    exchange: Literal["HOSE", "HNX"] | None = None,
) -> MarketAnalytics:
    return market_analytics(session, year, years, exchange)


@router.get("/companies/{ticker}", responses={404: {"description": "Company not found"}})
def company(ticker: Ticker, session: DBSession, years: Years = 10, year: FiscalYear = None) -> CompanyAnalytics:
    return company_analytics(session, ticker, years, year)
