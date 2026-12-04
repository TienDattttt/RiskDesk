from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import DBSession, require_role
from app.modules.analytics.schemas import CompanyAnalytics, MarketAnalytics
from app.modules.analytics.service import company_analytics, market_analytics
from app.modules.model_versions.runtime import resolve_active_model


router = APIRouter(
    prefix="/api/v1/analytics", tags=["analytics"],
    dependencies=[Depends(require_role("viewer", "analyst", "admin"))],
)

FiscalYear = Annotated[int | None, Query(ge=1, le=9999)]
CompanyYear = Annotated[int | None, Query(ge=1990, le=2100)]
Years = Annotated[int, Query(ge=2, le=20)]


def _active_model_info(request: Request, session: Session) -> tuple[str | None, float | None]:
    loaded_model, db_version = resolve_active_model(request.app.state, session)
    if db_version is not None:
        return db_version.version, db_version.threshold
    if loaded_model is not None:
        return loaded_model.model_version, loaded_model.threshold
    return None, None


@router.get("/market")
def market(
    request: Request,
    session: DBSession,
    year: FiscalYear = None,
    years: Years = 8,
    exchange: Literal["HOSE", "HNX"] | None = None,
) -> MarketAnalytics:
    version, threshold = _active_model_info(request, session)
    return market_analytics(session, year, years, exchange, model_version=version, ml_threshold=threshold)


@router.get("/companies/{ticker}", responses={404: {"description": "Company not found"}})
def company(
    ticker: str, request: Request, session: DBSession, years: Years = 10, year: CompanyYear = None,
) -> CompanyAnalytics:
    version, _ = _active_model_info(request, session)
    return company_analytics(session, ticker, years, year, model_version=version)
