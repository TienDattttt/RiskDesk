from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, status

from app.api.deps import DBSession, require_role
from app.modules.alerts.schemas import (
    AlertAssignment, AlertResponse, AlertSummary, InboxFilters, InboxPage, RuleCreate, RulePatch, RuleResponse,
)
from app.modules.alerts.service import AlertService
from app.modules.audit.middleware import audit_action
from app.modules.users.models import User
from app.modules.watchlist.schemas import MAX_SQL_ID


router = APIRouter(prefix="/api/v1/alerts", tags=["alerts"])
Reader = Annotated[User, Depends(require_role("viewer", "analyst", "admin"))]
Writer = Annotated[User, Depends(require_role("analyst", "admin"))]
ResourceId = Annotated[int, Path(ge=1, le=MAX_SQL_ID)]


@router.post("/rules", status_code=status.HTTP_201_CREATED)
@audit_action("alert.create_rule", failures_only=True)
def create_rule(body: RuleCreate, session: DBSession, request: Request, user: Writer) -> RuleResponse:
    return AlertService(session, user, request.state.request_id).create_rule(body)


@router.get("/rules")
@audit_action("alert.list_rules", failures_only=True)
def list_rules(session: DBSession, request: Request, user: Reader) -> list[RuleResponse]:
    return AlertService(session, user, request.state.request_id).list_rules()


@router.patch("/rules/{id}")
@audit_action("alert.patch_rule", failures_only=True)
def patch_rule(id: ResourceId, body: RulePatch, session: DBSession, request: Request, user: Writer) -> RuleResponse:
    return AlertService(session, user, request.state.request_id).patch_rule(id, body)


@router.delete("/rules/{id}", status_code=status.HTTP_204_NO_CONTENT)
@audit_action("alert.delete_rule", failures_only=True)
def delete_rule(id: ResourceId, session: DBSession, request: Request, user: Writer) -> None:
    AlertService(session, user, request.state.request_id).delete_rule(id)


@router.get("/summary")
@audit_action("alert.summary", failures_only=True)
def summary(session: DBSession, request: Request, user: Reader) -> AlertSummary:
    return AlertService(session, user, request.state.request_id).summary()


@router.get("")
@audit_action("alert.inbox", failures_only=True)
def inbox(filters: Annotated[InboxFilters, Query()], session: DBSession, request: Request, user: Reader) -> InboxPage:
    return AlertService(session, user, request.state.request_id).inbox(filters)


@router.patch("/{id}/ack")
@audit_action("alert.acknowledge", failures_only=True)
def acknowledge(id: ResourceId, session: DBSession, request: Request, user: Reader) -> AlertResponse:
    return AlertService(session, user, request.state.request_id).acknowledge(id)


@router.patch("/{id}/read")
@audit_action("alert.mark_read", failures_only=True)
def mark_read(id: ResourceId, session: DBSession, request: Request, user: Reader) -> AlertResponse:
    return AlertService(session, user, request.state.request_id).mark_read(id)


@router.patch("/{id}/assign")
@audit_action("alert.assign", failures_only=True)
def assign(id: ResourceId, body: AlertAssignment, session: DBSession, request: Request, user: Writer) -> AlertResponse:
    return AlertService(session, user, request.state.request_id).assign(id, body.assigned_to)
