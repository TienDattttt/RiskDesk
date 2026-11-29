import json
import logging
from datetime import date, datetime, timedelta
from enum import StrEnum

from fastapi import HTTPException
from sqlalchemy import func, select, true
from sqlalchemy.orm import Session
from starlette.datastructures import State

from app.api.deps import unauthorized
from app.core.config import Settings
from app.core.security import hash_password
from app.db.base import utc_timestamp
from app.db.session import acquire_transaction_lock
from app.modules.admin.schemas import (
    AuditEvent, AuditFilters, AuditPage, ModelVersionSummary, Role, UserCreate, UserPatch, UserSummary,
)
from app.modules.audit.models import AuditLog
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import ARCHIVED, PRODUCTION, STAGING, ModelArtifactError, load_registered_model
from app.modules.model_versions.runtime import publish_model
from app.modules.users.models import User
from app.modules.users.service import USER_CHANGES_LOCK, add_user


logger = logging.getLogger(__name__)


class AdminAction(StrEnum):
    LIST_USERS = "admin.user.list"
    CREATE_USER = "admin.user.create"
    UPDATE_USER = "admin.user.update"
    DELETE_USER = "admin.user.delete"
    LIST_AUDIT = "admin.audit_log.list"
    LIST_MODELS = "admin.model_version.list"
    PROMOTE_MODEL = "admin.model_version.promote"
    ROLLBACK_MODEL = "admin.model_version.rollback"


def _model_summary(version: ModelVersion) -> ModelVersionSummary:
    return ModelVersionSummary(
        id=version.id, version=version.version, stage=version.stage, metrics=json.loads(version.metrics),
        feature_names=json.loads(version.feature_names), threshold=version.threshold, trained_at=version.trained_at,
        promoted_at=version.promoted_at, promoted_by=version.promoted_by, artifact_sha256=version.artifact_sha256,
    )


class AdminService:
    def __init__(self, session: Session, actor: User, request_id: str, state: State) -> None:
        self.session = session
        self.actor_id = actor.id
        self.auth_version = actor.auth_version
        self.request_id = request_id
        self.state = state
        self.settings: Settings = state.settings

    def list_users(self, role: Role | None, is_active: bool | None) -> list[UserSummary]:
        query = select(User).order_by(User.id)
        if role is not None:
            query = query.where(User.role == role)
        if is_active is not None:
            query = query.where(User.is_active == is_active)
        users = [UserSummary.model_validate(user) for user in self.session.scalars(query)]
        self._record(AdminAction.LIST_USERS, "user", {"role": role, "is_active": is_active, "result_count": len(users)})
        return users

    def create_user(self, body: UserCreate) -> UserSummary:
        hashed = hash_password(body.password.get_secret_value())
        self._lock(USER_CHANGES_LOCK)
        user = add_user(
            self.session, email=body.email, full_name=body.full_name or body.email, role=body.role, hashed_password=hashed,
        )
        result = UserSummary.model_validate(user)
        self._record(AdminAction.CREATE_USER, "user", {"after": result.model_dump(mode="json")}, entity_id=user.id)
        return result

    def update_user(self, user_id: int, body: UserPatch) -> UserSummary:
        return self._change_user(user_id, body, AdminAction.UPDATE_USER)

    def delete_user(self, user_id: int) -> None:
        self._change_user(user_id, UserPatch(is_active=False), AdminAction.DELETE_USER)

    def _change_user(self, user_id: int, body: UserPatch, action: AdminAction) -> UserSummary:
        self._lock(USER_CHANGES_LOCK)
        user = self.session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        before = UserSummary.model_validate(user)
        role = body.role if body.role is not None else user.role
        active = body.is_active if body.is_active is not None else user.is_active
        if user.role == "admin" and user.is_active and (role != "admin" or not active):
            another_admin = self.session.scalar(select(User.id).where(
                User.id != user_id, User.role == "admin", User.is_active == true(),
            ).limit(1))
            if another_admin is None:
                raise HTTPException(status_code=409, detail="The last active admin must stay active")

        password_reset = body.password is not None
        if body.password is not None:
            user.hashed_password = hash_password(body.password.get_secret_value())
        if password_reset or role != user.role or (user.is_active and not active):
            user.auth_version += 1
        user.role = role
        user.is_active = active
        after = UserSummary.model_validate(user)
        self._record(action, "user", {
            "before": before.model_dump(mode="json"),
            "after": after.model_dump(mode="json"),
            "password_reset": password_reset,
        }, entity_id=user.id)
        return after

    def audit_logs(self, filters: AuditFilters) -> AuditPage:
        snapshot = filters.snapshot_id
        if snapshot is None:
            snapshot = self.session.scalar(select(func.max(AuditLog.id))) or 0
        query = select(AuditLog).where(AuditLog.id <= snapshot)
        if filters.user_id is not None:
            query = query.where(AuditLog.user_id == filters.user_id)
        if filters.action == "export_report":
            query = query.where(AuditLog.action.in_(("export_report", "report.create")))
        elif filters.action is not None:
            query = query.where(AuditLog.action == filters.action)
        if filters.entity_type is not None:
            query = query.where(AuditLog.entity_type == filters.entity_type)
        if filters.date_from is not None:
            query = query.where(AuditLog.created_at >= filters.utc_bound(filters.date_from))
        if isinstance(filters.date_to, datetime):
            query = query.where(AuditLog.created_at <= filters.utc_bound(filters.date_to))
        elif filters.date_to is not None and filters.date_to < date.max:
            query = query.where(AuditLog.created_at < filters.utc_bound(filters.date_to + timedelta(days=1)))
        count = query.with_only_columns(func.count_big(AuditLog.id))
        total = self.session.scalar(count) or 0
        rows = self.session.scalars(query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                                    .offset((filters.page - 1) * filters.page_size).limit(filters.page_size))
        items = [
            AuditEvent(
                id=row.id, user_id=row.user_id, action=row.action, entity_type=row.entity_type, entity_id=row.entity_id,
                payload=json.loads(row.payload) if row.payload is not None else None,
                created_at=row.created_at, request_id=row.request_id,
            )
            for row in rows
        ]
        self._record(AdminAction.LIST_AUDIT, "audit_log", {
            "filters": filters.model_dump(mode="json", exclude_none=True),
            "snapshot_id": snapshot, "result_count": len(items),
        })
        return AuditPage(items=items, page=filters.page, page_size=filters.page_size, total=total, snapshot_id=snapshot)

    def list_models(self) -> list[ModelVersionSummary]:
        versions = self.session.scalars(
            select(ModelVersion).order_by(ModelVersion.trained_at.desc(), ModelVersion.id.desc()),
        )
        items = [_model_summary(version) for version in versions]
        self._record(AdminAction.LIST_MODELS, "model_version", {"result_count": len(items)})
        return items

    def promote(self, version_id: int) -> ModelVersionSummary:
        self._lock("admin_model_promotion")
        version = self.session.get(ModelVersion, version_id)
        if version is None:
            raise HTTPException(status_code=404, detail="Model version not found")
        if version.stage != STAGING:
            raise HTTPException(status_code=409, detail="Only staging model versions can be promoted")
        return self._activate(version, AdminAction.PROMOTE_MODEL)

    def rollback(self, active_id: int) -> ModelVersionSummary:
        self._lock("admin_model_promotion")
        current = self.session.get(ModelVersion, active_id)
        if current is None:
            raise HTTPException(status_code=404, detail="Model version not found")
        if current.stage != PRODUCTION:
            raise HTTPException(status_code=409, detail="Only the production model can be rolled back")
        previous = self.session.scalar(
            select(ModelVersion).where(ModelVersion.stage == ARCHIVED)
            .order_by(ModelVersion.promoted_at.desc(), ModelVersion.id.desc()).limit(1)
        )
        if previous is None:
            raise HTTPException(status_code=409, detail="No previous production model is available")
        return self._activate(previous, AdminAction.ROLLBACK_MODEL)

    def _activate(self, version: ModelVersion, action: AdminAction) -> ModelVersionSummary:
        from_stage = version.stage
        try:
            model = load_registered_model(version, self.settings)
        except ModelArtifactError:
            logger.warning("model_activation_artifact_invalid version_id=%s", version.id, exc_info=True)
            raise HTTPException(status_code=409, detail="Model artifact is unavailable or does not match its registry entry") from None

        self._lock(USER_CHANGES_LOCK)
        previous = self.session.scalars(select(ModelVersion).where(ModelVersion.stage == PRODUCTION)
                                        .order_by(ModelVersion.id)).all()
        for current in previous:
            current.stage = ARCHIVED
        version.stage = PRODUCTION
        version.promoted_at = self.session.execute(select(utc_timestamp())).scalar_one()
        version.promoted_by = self.actor_id
        version.artifact_sha256 = model.artifact_sha256
        result = _model_summary(version)
        self._record(action, "model_version", {
            "version": version.version, "from_stage": from_stage, "to_stage": PRODUCTION,
            "artifact_sha256": model.artifact_sha256,
            "previous_production_versions": [current.version for current in previous],
        }, entity_id=version.id)
        publish_model(self.state, result.id, model)
        return result

    def _lock(self, resource: str) -> None:
        if not acquire_transaction_lock(self.session, resource):
            raise HTTPException(status_code=503, detail="Another administration change is in progress")
        # The actor's role or token may have changed while this request waited for the lock.
        actor = self.session.get(User, self.actor_id, populate_existing=True)
        if actor is None or not actor.is_active or self.auth_version != actor.auth_version:
            raise unauthorized()
        if actor.role != "admin":
            raise HTTPException(status_code=403, detail="Insufficient permissions")

    def _record(self, action: AdminAction, entity_type: str, payload: dict, *, entity_id: int | None = None) -> None:
        self.session.add(AuditLog(
            user_id=self.actor_id, action=action.value, entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None, request_id=self.request_id,
            payload=json.dumps(payload),
        ))
        self.session.commit()
