from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, status

from app.api.deps import DBSession, require_role
from app.modules.audit.middleware import audit_action
from app.modules.inference.router import ModelDependency
from app.modules.screening.schemas import (
    Direction, Exchange, FilterRequest, RankingPage, SavedView, ScreeningCompany, ScreeningOptions,
    Transition, ViewCreate, ViewPatch,
)
from app.modules.screening.service import ScreeningService
from app.modules.users.models import User
from app.modules.watchlist.schemas import MAX_SQL_ID


router = APIRouter(
    prefix="/api/v1/screening",
    tags=["screening"],
    dependencies=[Depends(require_role("viewer", "analyst", "admin"))],
)
Reader = Annotated[User, Depends(require_role("viewer", "analyst", "admin"))]
ViewId = Annotated[int, Path(ge=1, le=MAX_SQL_ID)]


def get_service(session: DBSession, user: Reader, request: Request) -> ScreeningService:
    return ScreeningService(session, user.id, request.state.request_id)


Service = Annotated[ScreeningService, Depends(get_service)]


@router.get("/options")
@audit_action("screening.options", failures_only=True)
def options(service: Service, model: ModelDependency) -> ScreeningOptions:
    return service.options(model)


@router.get("/ranking")
@audit_action("screening.ranking", failures_only=True)
def ranking(
    service: Service,
    model: ModelDependency,
    year: Annotated[int, Query(ge=1, le=9999)],
    page: Annotated[int, Query(ge=1, le=MAX_SQL_ID)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
    sort_by: Annotated[str, Query(min_length=1)] = "score",
    order: Direction = "desc",
    exchange: Exchange | None = None,
    transition: Transition | None = None,
) -> RankingPage:
    return service.ranking(year, page, page_size, sort_by, order, model, exchange, transition)


@router.post("/filter")
@audit_action("screening.filter", failures_only=True)
def filter_companies(body: FilterRequest, service: Service, model: ModelDependency) -> list[ScreeningCompany]:
    return service.filter(body, model)


@router.post("/views", status_code=status.HTTP_201_CREATED)
@audit_action("screening.create_view", failures_only=True)
def create_view(body: ViewCreate, service: Service, model: ModelDependency) -> SavedView:
    return service.create_view(body, model)


@router.get("/views")
@audit_action("screening.list_views", failures_only=True)
def list_views(service: Service) -> list[SavedView]:
    return service.list_views()


@router.patch("/views/{id}")
@audit_action("screening.update_view", failures_only=True)
def update_view(id: ViewId, body: ViewPatch, service: Service, model: ModelDependency) -> SavedView:
    return service.update_view(id, body, model)


@router.get("/views/{id}/run")
@audit_action("screening.run_view", failures_only=True)
def run_view(id: ViewId, service: Service, model: ModelDependency) -> list[ScreeningCompany]:
    return service.run_view(id, model)


@router.delete("/views/{id}", status_code=status.HTTP_204_NO_CONTENT)
@audit_action("screening.delete_view", failures_only=True)
def delete_view(id: ViewId, service: Service) -> None:
    service.delete_view(id)
