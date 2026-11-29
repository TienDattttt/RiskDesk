from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from app.api.deps import DBSession, require_role
from app.modules.alerts.schemas import AlertAssignment, AlertResponse, InboxFilters, InboxPage, RuleCreate, RulePatch, RuleResponse
from app.modules.alerts.service import AlertService
from app.modules.users.models import User
from app.modules.watchlist.schemas import MAX_SQL_ID


router = APIRouter(prefix="/api/v1/alerts", tags=["alerts"])
Reader = Annotated[User, Depends(require_role("viewer", "analyst", "admin"))]
Writer = Annotated[User, Depends(require_role("analyst", "admin"))]
ResourceId = Annotated[int, Path(ge=1, le=MAX_SQL_ID)]


@router.post("/rules", status_code=status.HTTP_201_CREATED)
def create_rule(body: RuleCreate, session: DBSession, user: Writer) -> RuleResponse:
    return AlertService(session, user).create_rule(body)


@router.get("/rules")
def list_rules(session: DBSession, user: Reader) -> list[RuleResponse]:
    return AlertService(session, user).list_rules()


@router.patch("/rules/{id}")
def patch_rule(id: ResourceId, body: RulePatch, session: DBSession, user: Writer) -> RuleResponse:
    return AlertService(session, user).patch_rule(id, body)


@router.delete("/rules/{id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(id: ResourceId, session: DBSession, user: Writer) -> None:
    AlertService(session, user).delete_rule(id)


@router.get("")
def inbox(filters: Annotated[InboxFilters, Query()], session: DBSession, user: Reader) -> InboxPage:
    return AlertService(session, user).inbox(filters)


@router.patch("/{id}/ack")
def acknowledge(id: ResourceId, session: DBSession, user: Reader) -> AlertResponse:
    return AlertService(session, user).acknowledge(id)


@router.patch("/{id}/read")
def mark_read(id: ResourceId, session: DBSession, user: Reader) -> AlertResponse:
    return AlertService(session, user).mark_read(id)


@router.patch("/{id}/assign")
def assign(id: ResourceId, body: AlertAssignment, session: DBSession, user: Writer) -> AlertResponse:
    return AlertService(session, user).assign(id, body.assigned_to)
