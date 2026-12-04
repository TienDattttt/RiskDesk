from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import DBSession, require_role
from app.modules.model_versions.runtime import active_production_version_name
from app.modules.portfolio.schemas import (
    Direction, Distribution, GroupBy, Heatmap, Movers, Summary, Transitions, Trend,
)
from app.modules.portfolio.service import PortfolioService


router = APIRouter(
    prefix="/api/v1/portfolio",
    tags=["portfolio"],
    dependencies=[Depends(require_role("viewer", "analyst", "admin"))],
)


def get_service(request: Request, session: DBSession) -> PortfolioService:
    return PortfolioService(
        session,
        request.app.state.redis,
        model_version=active_production_version_name(request.app.state, session),
    )


Service = Annotated[PortfolioService, Depends(get_service)]
FiscalYear = Annotated[int | None, Query(ge=1, le=9999)]


@router.get("/summary")
def summary(service: Service, year: FiscalYear = None) -> Summary:
    return service.summary(year)


@router.get("/distribution")
def distribution(service: Service, year: FiscalYear = None, group_by: GroupBy = "exchange") -> Distribution:
    return service.distribution(year, group_by)


@router.get("/movers")
def movers(
    service: Service,
    year: FiscalYear = None,
    direction: Direction = "worse",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    same_basis: bool = False,
) -> Movers:
    return service.movers(year, direction, limit, same_basis=same_basis)


@router.get("/transitions")
def transitions(
    service: Service,
    year: FiscalYear = None,
    same_basis: bool = True,
) -> Transitions:
    return service.transitions(year, same_basis=same_basis)


@router.get("/trend")
def trend(service: Service, years: Annotated[int, Query(ge=1, le=100)] = 5) -> Trend:
    return service.trend(years)


@router.get("/sector-heatmap")
def sector_heatmap(service: Service, year: FiscalYear = None) -> Heatmap:
    return service.heatmap(year)
