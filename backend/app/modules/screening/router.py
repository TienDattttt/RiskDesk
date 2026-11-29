from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from app.api.deps import CurrentUser, DBSession
from app.modules.inference.router import ModelDependency
from app.modules.screening.schemas import (
    Direction, Exchange, FilterRequest, RankingPage, SavedView, ScreeningCompany, ScreeningOptions, ViewCreate,
)
from app.modules.screening.service import ScreeningService
from app.modules.watchlist.schemas import MAX_SQL_ID


router = APIRouter(prefix="/api/v1/screening", tags=["screening"])
ViewId = Annotated[int, Path(ge=1, le=MAX_SQL_ID)]


def get_service(session: DBSession, user: CurrentUser) -> ScreeningService:
    return ScreeningService(session, user.id)


Service = Annotated[ScreeningService, Depends(get_service)]


@router.get("/options")
def options(service: Service, model: ModelDependency) -> ScreeningOptions:
    return service.options(model)


@router.get("/ranking")
def ranking(
    service: Service,
    model: ModelDependency,
    year: Annotated[int, Query(ge=1, le=9999)],
    page: Annotated[int, Query(ge=1, le=MAX_SQL_ID)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
    sort_by: Annotated[str, Query(min_length=1)] = "score",
    order: Direction = "desc",
    exchange: Exchange | None = None,
) -> RankingPage:
    return service.ranking(year, page, page_size, sort_by, order, model, exchange)


@router.post("/filter")
def filter_companies(body: FilterRequest, service: Service, model: ModelDependency) -> list[ScreeningCompany]:
    return service.filter(body, model)


@router.post("/views", status_code=status.HTTP_201_CREATED)
def create_view(body: ViewCreate, service: Service, model: ModelDependency) -> SavedView:
    return service.create_view(body, model)


@router.get("/views")
def list_views(service: Service) -> list[SavedView]:
    return service.list_views()


@router.get("/views/{id}/run")
def run_view(id: ViewId, service: Service, model: ModelDependency) -> list[ScreeningCompany]:
    return service.run_view(id, model)


@router.delete("/views/{id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_view(id: ViewId, service: Service) -> None:
    service.delete_view(id)
