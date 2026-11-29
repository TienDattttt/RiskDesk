from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from pydantic import BeforeValidator

from app.api.deps import DBSession, require_role
from app.modules.users.models import User
from app.modules.watchlist.schemas import (
    MAX_SQL_ID,
    WatchlistChanges,
    WatchlistCreate,
    WatchlistDetail,
    WatchlistItemCreate,
    WatchlistItemPatch,
    WatchlistItemResponse,
    WatchlistPatch,
    WatchlistSummary,
    as_utc,
)
from app.modules.watchlist.service import WatchlistService


router = APIRouter(prefix="/api/v1/watchlists", tags=["watchlists"])
Reader = Annotated[User, Depends(require_role("viewer", "analyst", "admin"))]
Writer = Annotated[User, Depends(require_role("analyst", "admin"))]
ResourceId = Annotated[int, Path(ge=1, le=MAX_SQL_ID)]


def parse_since(value: str | None) -> datetime | None:
    if value is None:
        return None
    if len(value) < 10 or value[4] != "-" or value[7] != "-" or (len(value) > 10 and value[10] not in "T "):
        raise ValueError("Use an ISO date or datetime")
    try:
        return as_utc(datetime.fromisoformat(value)).replace(tzinfo=None)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Use an ISO date or datetime") from exc


Since = Annotated[
    datetime | None,
    BeforeValidator(parse_since),
    Query(description="ISO date or datetime. Defaults to the caller's last detail view. Naive values are UTC."),
]


def write_service(session: DBSession, user: Writer, request: Request) -> WatchlistService:
    return WatchlistService(session, user, request.state.request_id)


WriteService = Annotated[WatchlistService, Depends(write_service)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_watchlist(body: WatchlistCreate, service: WriteService) -> WatchlistSummary:
    return service.create(body)


@router.get("")
def list_watchlists(session: DBSession, user: Reader) -> list[WatchlistSummary]:
    return WatchlistService(session, user).list_watchlists()


@router.get("/{id}")
def get_watchlist(id: ResourceId, session: DBSession, user: Reader, response: Response) -> WatchlistDetail:
    response.headers["Cache-Control"] = "no-store"
    return WatchlistService(session, user).detail(id)


@router.patch("/{id}")
def update_watchlist(id: ResourceId, body: WatchlistPatch, service: WriteService) -> WatchlistSummary:
    return service.update(id, body)


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_watchlist(id: ResourceId, service: WriteService) -> None:
    service.delete(id)


@router.post("/{id}/items", status_code=status.HTTP_201_CREATED)
def add_watchlist_item(id: ResourceId, body: WatchlistItemCreate, service: WriteService) -> WatchlistItemResponse:
    return service.add_item(id, body)


@router.patch("/{id}/items/{company_id}")
def update_watchlist_item(
    id: ResourceId, company_id: ResourceId, body: WatchlistItemPatch, service: WriteService,
) -> WatchlistItemResponse:
    return service.update_item(id, company_id, body)


@router.delete("/{id}/items/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_watchlist_item(id: ResourceId, company_id: ResourceId, service: WriteService) -> None:
    service.delete_item(id, company_id)


@router.get("/{id}/changes")
def get_watchlist_changes(
    id: ResourceId, session: DBSession, user: Reader, response: Response, since: Since = None,
) -> WatchlistChanges:
    response.headers["Cache-Control"] = "no-store"
    return WatchlistService(session, user).changes(id, since)
