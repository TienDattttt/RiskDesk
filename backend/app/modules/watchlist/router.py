from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from pydantic import BeforeValidator

from app.modules.audit.middleware import audit_action
from app.api.deps import DBSession, require_role
from app.modules.model_versions.runtime import active_production_version_name
from app.modules.users.models import User
from app.modules.watchlist.schemas import (
    MAX_SQL_ID,
    AssignedWatchlistItem,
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


router = APIRouter(
    prefix="/api/v1/watchlists",
    tags=["watchlists"],
    dependencies=[Depends(require_role("analyst", "admin"))],
)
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
    version = active_production_version_name(request.app.state, session)
    return WatchlistService(session, user, request.state.request_id, model_version=version)


WriteService = Annotated[WatchlistService, Depends(write_service)]


@router.post("", status_code=status.HTTP_201_CREATED)
@audit_action("watchlist.create_watchlist", failures_only=True)
def create_watchlist(body: WatchlistCreate, service: WriteService) -> WatchlistSummary:
    return service.create(body)


@router.get("")
@audit_action("watchlist.list_watchlists", failures_only=True)
def list_watchlists(request: Request, session: DBSession, user: Writer) -> list[WatchlistSummary]:
    version = active_production_version_name(request.app.state, session)
    return WatchlistService(session, user, model_version=version).list_watchlists()


@router.get("/assigned")
@audit_action("watchlist.list_assigned", failures_only=True)
def list_assigned_items(request: Request, session: DBSession, user: Writer) -> list[AssignedWatchlistItem]:
    version = active_production_version_name(request.app.state, session)
    return WatchlistService(session, user, model_version=version).list_assigned()


@router.get("/{id}")
@audit_action("watchlist.get_watchlist", failures_only=True)
def get_watchlist(id: ResourceId, request: Request, session: DBSession, user: Writer, response: Response) -> WatchlistDetail:
    response.headers["Cache-Control"] = "no-store"
    version = active_production_version_name(request.app.state, session)
    return WatchlistService(session, user, model_version=version).detail(id)


@router.post("/{id}/ack-view")
@audit_action("watchlist.ack_view", failures_only=True)
def ack_watchlist_view(
    id: ResourceId, request: Request, session: DBSession, user: Writer, response: Response,
) -> WatchlistDetail:
    response.headers["Cache-Control"] = "no-store"
    version = active_production_version_name(request.app.state, session)
    return WatchlistService(session, user, request.state.request_id, model_version=version).ack_view(id)


@router.patch("/{id}")
@audit_action("watchlist.update_watchlist", failures_only=True)
def update_watchlist(id: ResourceId, body: WatchlistPatch, service: WriteService) -> WatchlistSummary:
    return service.update(id, body)


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
@audit_action("watchlist.delete_watchlist", failures_only=True)
def delete_watchlist(id: ResourceId, service: WriteService) -> None:
    service.delete(id)


@router.post("/{id}/items", status_code=status.HTTP_201_CREATED)
@audit_action("watchlist.add_watchlist_item", failures_only=True)
def add_watchlist_item(id: ResourceId, body: WatchlistItemCreate, service: WriteService) -> WatchlistItemResponse:
    return service.add_item(id, body)


@router.patch("/{id}/items/{company_id}")
@audit_action("watchlist.update_watchlist_item", failures_only=True)
def update_watchlist_item(
    id: ResourceId, company_id: ResourceId, body: WatchlistItemPatch, service: WriteService,
) -> WatchlistItemResponse:
    return service.update_item(id, company_id, body)


@router.delete("/{id}/items/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
@audit_action("watchlist.delete_watchlist_item", failures_only=True)
def delete_watchlist_item(id: ResourceId, company_id: ResourceId, service: WriteService) -> None:
    service.delete_item(id, company_id)


@router.get("/{id}/changes")
@audit_action("watchlist.get_watchlist_changes", failures_only=True)
def get_watchlist_changes(
    id: ResourceId, request: Request, session: DBSession, user: Writer, response: Response, since: Since = None,
) -> WatchlistChanges:
    response.headers["Cache-Control"] = "no-store"
    version = active_production_version_name(request.app.state, session)
    return WatchlistService(session, user, model_version=version).changes(id, since)
