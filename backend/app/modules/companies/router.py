from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import DBSession, require_role
from app.modules.companies.schemas import (
    CompanyList,
    CompanyProfile,
    DirectoryRiskFilter,
    DirectorySortBy,
    FinancialTrend,
    PeerComparison,
    ScoreBreakdown,
    ScoreHistory,
)
from app.modules.companies.service import CompanyService
from app.modules.model_versions.runtime import active_production_version_name, resolve_active_model

router = APIRouter(
    prefix="/api/v1/companies",
    tags=["companies"],
    dependencies=[Depends(require_role("viewer", "analyst", "admin"))],
)

Years = Annotated[int, Query(ge=1, le=100)]
FiscalYear = Annotated[int | None, Query(ge=1, le=9999)]
ProfileYear = Annotated[int | None, Query(ge=1990, le=2100)]


def get_service(request: Request, session: DBSession) -> CompanyService:
    return CompanyService(session, model_version=active_production_version_name(request.app.state, session))


Service = Annotated[CompanyService, Depends(get_service)]


@router.get("")
def list_companies(
    service: Service,
    page: Annotated[int, Query(ge=1, le=21_474_836)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    exchange: Annotated[str | None, Query(min_length=1, max_length=10)] = None,
    search: Annotated[str | None, Query(min_length=1, max_length=500)] = None,
    risk_level: DirectoryRiskFilter | None = None,
    sort_by: DirectorySortBy = "ticker",
) -> CompanyList:
    return service.list_companies(page, page_size, exchange, search, risk_level=risk_level, sort_by=sort_by)


@router.get("/{ticker}", responses={404: {"description": "Company not found"}})
def profile(ticker: str, service: Service, year: ProfileYear = None) -> CompanyProfile:
    return service.profile(ticker, year=year)


@router.get("/{ticker}/score-history", responses={404: {"description": "Company not found"}})
def score_history(ticker: str, service: Service, years: Years = 5) -> ScoreHistory:
    return service.score_history(ticker, years)


@router.get("/{ticker}/score-breakdown", responses={404: {"description": "Company or score not found"}})
def score_breakdown(
    ticker: str, request: Request, session: DBSession, service: Service, year: FiscalYear = None,
) -> ScoreBreakdown:
    model, _ = resolve_active_model(request.app.state, session)
    return service.score_breakdown(ticker, year, model=model)


@router.get("/{ticker}/financial-trend", responses={404: {"description": "Company not found"}})
def financial_trend(
    ticker: str, session: DBSession, metric: Annotated[str, Query(min_length=1, max_length=128)], years: Years = 5,
) -> FinancialTrend:
    return CompanyService(session).financial_trend(ticker, metric, years)


@router.get("/{ticker}/peers", responses={404: {"description": "Company or financial data not found"}})
def peers(ticker: str, service: Service, year: FiscalYear = None) -> PeerComparison:
    return service.peers(ticker, year)
