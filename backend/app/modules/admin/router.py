from typing import Annotated
from uuid import UUID

from celery.exceptions import CeleryError
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

from sqlalchemy import select

from app.api.deps import DBSession, require_role
from app.core.rate_limit import enforce_rate_limit, rate_limit_key
from app.modules.admin.schemas import (
    AuditFilters, AuditPage, BatchScoringRequest, JobAccepted, JobStatus, ModelVersionSummary,
    ResetLinkResponse, Role, RollbackRequest, UserCreate, UserPatch, UserProvisioned, UserSummary,
)
from app.modules.admin.service import AdminAction, AdminService
from app.modules.audit.middleware import audit_action
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import PRODUCTION, VN_DISTRESS
from app.modules.users.models import User
from app.modules.watchlist.schemas import MAX_SQL_ID
from app.workers.celery_app import RUN_BATCH_SCORING


router = APIRouter(prefix="/api/v1/admin", tags=["admin"])
AdminUser = Annotated[User, Depends(require_role("admin"))]
ResourceId = Annotated[int, Path(ge=1, le=MAX_SQL_ID)]


def get_service(session: DBSession, actor: AdminUser, request: Request, response: Response) -> AdminService:
    response.headers["Cache-Control"] = "private, no-store"
    return AdminService(session, actor, request.state.request_id, request.app.state)


Service = Annotated[AdminService, Depends(get_service)]


@router.get("/users")
@audit_action(AdminAction.LIST_USERS, failures_only=True)
def list_users(service: Service, role: Role | None = None, is_active: bool | None = None) -> list[UserSummary]:
    return service.list_users(role, is_active)


@router.post("/users", status_code=status.HTTP_201_CREATED)
@audit_action(AdminAction.CREATE_USER, failures_only=True)
def create_user(body: UserCreate, service: Service) -> UserProvisioned:
    return service.create_user(body)


@router.post("/users/{id}/reissue-invite")
@audit_action(AdminAction.REISSUE_INVITE, failures_only=True)
def reissue_invite(id: ResourceId, service: Service) -> UserProvisioned:
    return service.reissue_invite(id)


@router.post("/users/{id}/reset-link")
@audit_action(AdminAction.RESET_LINK, failures_only=True)
def issue_reset_link(id: ResourceId, service: Service, request: Request) -> ResetLinkResponse:
    enforce_rate_limit(request.app.state.redis, rate_limit_key("admin-password-guidance-target", str(id)), 3, 3600, fail_closed=True)
    enforce_rate_limit(request.app.state.redis, rate_limit_key("admin-password-guidance-actor", str(service.actor_id)), 10, 3600, fail_closed=True)
    return service.issue_reset_link(id)


@router.patch("/users/{id}")
@audit_action(AdminAction.UPDATE_USER, failures_only=True)
def update_user(id: ResourceId, body: UserPatch, service: Service) -> UserSummary:
    return service.update_user(id, body)


@router.delete("/users/{id}", status_code=status.HTTP_204_NO_CONTENT)
@audit_action(AdminAction.DELETE_USER, failures_only=True)
def delete_user(id: ResourceId, service: Service) -> None:
    service.delete_user(id)


@router.post("/users/{id}/reactivate")
@audit_action(AdminAction.REACTIVATE_USER, failures_only=True)
def reactivate_user(id: ResourceId, service: Service) -> UserSummary:
    return service.reactivate_user(id)


@router.get("/audit-logs")
@audit_action(AdminAction.LIST_AUDIT, failures_only=True)
def audit_logs(filters: Annotated[AuditFilters, Query()], service: Service) -> AuditPage:
    return service.audit_logs(filters)


@router.get("/model-versions")
@audit_action(AdminAction.LIST_MODELS, failures_only=True)
def list_models(service: Service) -> list[ModelVersionSummary]:
    return service.list_models()


@router.post("/model-versions/{id}/promote")
@audit_action(AdminAction.PROMOTE_MODEL, failures_only=True)
def promote_model(id: ResourceId, service: Service) -> ModelVersionSummary:
    return service.promote(id)


@router.post("/model-versions/{id}/rollback")
@audit_action(AdminAction.ROLLBACK_MODEL, failures_only=True)
def rollback_model(id: ResourceId, service: Service, body: RollbackRequest | None = None) -> ModelVersionSummary:
    return service.rollback(id, body.target_version_id if body is not None else None)


@router.post("/jobs/batch-scoring", status_code=status.HTTP_202_ACCEPTED)
@audit_action("admin.job.batch_scoring")
def queue_batch_scoring(
    body: BatchScoringRequest, request: Request, response: Response, session: DBSession, actor: AdminUser,
) -> JobAccepted:
    if body.model_version_id is not None:
        version = session.get(ModelVersion, body.model_version_id)
        if version is None:
            raise HTTPException(status_code=404, detail="Model version not found")
        if version.model_family != VN_DISTRESS:
            raise HTTPException(status_code=422, detail="Batch scoring only supports vn_distress model versions")
    else:
        has_production = session.scalar(
            select(ModelVersion.id)
            .where(ModelVersion.model_family == VN_DISTRESS, ModelVersion.stage == PRODUCTION)
            .limit(1)
        )
        if has_production is None:
            raise HTTPException(status_code=409, detail="No production vn_distress model version is active")
    try:
        task = request.app.state.celery.send_task(
            RUN_BATCH_SCORING,
            kwargs=body.model_dump() | {"user_id": actor.id, "request_id": request.state.request_id},
            retry=False,
        )
    except (CeleryError, RedisError, OperationalError, OSError) as exc:
        raise HTTPException(status_code=503, detail="Batch scoring queue is unavailable") from exc
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Location"] = request.url_for("get_job_status", task_id=task.id).path
    return JobAccepted(task_id=task.id)


@router.get("/jobs/{task_id}")
@audit_action("admin.job.status", failures_only=True)
def get_job_status(task_id: UUID, request: Request, response: Response, _actor: AdminUser) -> JobStatus:
    response.headers["Cache-Control"] = "private, no-store"
    try:
        metadata = request.app.state.celery.backend.get_task_meta(str(task_id))
    except (CeleryError, RedisError, OSError) as exc:
        raise HTTPException(status_code=503, detail="Job status is unavailable") from exc
    state = metadata["status"]
    return JobStatus(
        task_id=task_id,
        status=state,
        result=metadata["result"] if state == "SUCCESS" and isinstance(metadata["result"], dict) else None,
        error="Batch scoring failed" if state == "FAILURE" else None,
    )
