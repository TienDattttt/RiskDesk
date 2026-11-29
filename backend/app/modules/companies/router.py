from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DBSession, require_role
from app.modules.companies.schemas import (
    CompanyList,
    CompanyProfile,
    FinancialTrend,
    PeerComparison,
    ScoreBreakdown,
    ScoreHistory,
)
from app.modules.companies.service import CompanyService

router = APIRouter(
    prefix="/api/v1/companies",
    tags=["companies"],
    dependencies=[Depends(require_role("viewer", "analyst", "admin"))],
)

Years = Annotated[int, Query(ge=1, le=100)]
FiscalYear = Annotated[int | None, Query(ge=1, le=9999)]


@router.get("")
def list_companies(
    session: DBSession,
    page: Annotated[int, Query(ge=1, le=21_474_836)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    exchange: Annotated[str | None, Query(min_length=1, max_length=10)] = None,
    search: Annotated[str | None, Query(min_length=1, max_length=500)] = None,
) -> CompanyList:
    return CompanyService(session).list_companies(page, page_size, exchange, search)


@router.get("/{ticker}", responses={404: {"description": "Company not found"}})
def profile(ticker: str, session: DBSession) -> CompanyProfile:
    return CompanyService(session).profile(ticker)


@router.get("/{ticker}/score-history", responses={404: {"description": "Company not found"}})
def score_history(ticker: str, session: DBSession, years: Years = 5) -> ScoreHistory:
    return CompanyService(session).score_history(ticker, years)


@router.get("/{ticker}/score-breakdown", responses={404: {"description": "Company or score not found"}})
def score_breakdown(ticker: str, session: DBSession, year: FiscalYear = None) -> ScoreBreakdown:
    return CompanyService(session).score_breakdown(ticker, year)


@router.get("/{ticker}/financial-trend", responses={404: {"description": "Company not found"}})
def financial_trend(
    ticker: str, session: DBSession, metric: Annotated[str, Query(min_length=1, max_length=128)], years: Years = 5,
) -> FinancialTrend:
    return CompanyService(session).financial_trend(ticker, metric, years)


@router.get("/{ticker}/peers", responses={404: {"description": "Company or financial data not found"}})
def peers(ticker: str, session: DBSession, year: FiscalYear = None) -> PeerComparison:
    return CompanyService(session).peers(ticker, year)
