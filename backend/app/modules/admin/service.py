import json
import logging
from datetime import date, datetime, timedelta
from enum import StrEnum
from uuid import uuid4

from fastapi import HTTPException
from redis.exceptions import RedisError
from sqlalchemy import func, select, true, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.datastructures import State

from app.api.deps import unauthorized
from app.core.config import Settings
from app.core.mailer import send_invite_email, send_password_recovery_guidance
from app.db.base import utc_timestamp
from app.db.session import acquire_transaction_lock
from app.modules.admin.schemas import (
    AuditEvent,
    AuditFilters,
    AuditPage,
    ModelVersionSummary,
    ResetLinkResponse,
    Role,
    UserCreate,
    UserPatch,
    UserProvisioned,
    UserSummary,
)
from app.modules.alerts.models import AlertRule
from app.modules.audit.models import AuditLog
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import (
    ARCHIVED,
    PRODUCTION,
    STAGING,
    US_BANKRUPTCY,
    ModelArtifactError,
    load_registered_bankruptcy_release,
    load_registered_model,
)
from app.modules.model_versions.runtime import publish_bankruptcy_model, publish_model
from app.modules.portfolio.service import CACHE_GENERATION_KEY
from app.modules.users.models import User
from app.modules.users.service import (
    USER_CHANGES_LOCK,
    add_user,
    invalidate_user_tokens,
    issue_account_token,
    utc_now,
)


logger = logging.getLogger(__name__)


class AdminAction(StrEnum):
    LIST_USERS = "admin.user.list"
    CREATE_USER = "admin.user.create"
    REISSUE_INVITE = "admin.user.reissue_invite"
    RESET_LINK = "admin.user.reset_link"
    UPDATE_USER = "admin.user.update"
    DELETE_USER = "admin.user.delete"
    REACTIVATE_USER = "admin.user.reactivate"
    LIST_AUDIT = "admin.audit_log.list"
    LIST_MODELS = "admin.model_version.list"
    PROMOTE_MODEL = "admin.model_version.promote"
    ROLLBACK_MODEL = "admin.model_version.rollback"


def _model_summary(version: ModelVersion, *, rollback_target_version: str | None = None) -> ModelVersionSummary:
    return ModelVersionSummary(
        id=version.id,
        version=version.version,
        model_family=version.model_family,
        stage=version.stage,
        metrics=json.loads(version.metrics),
        feature_names=json.loads(version.feature_names),
        threshold=version.threshold,
        trained_at=version.trained_at,
        promoted_at=version.promoted_at,
        promoted_by=version.promoted_by,
        artifact_sha256=version.artifact_sha256,
        rolled_back_at=version.rolled_back_at,
        rollback_target_version=rollback_target_version,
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
            query = query.where(User.role.in_(("analyst", "viewer"))) if role == "analyst" else query.where(User.role == role)
        if is_active is not None:
            query = query.where(User.is_active == is_active)
        users = [UserSummary.model_validate(user) for user in self.session.scalars(query)]
        self._record(AdminAction.LIST_USERS, "user", {"role": role, "is_active": is_active, "result_count": len(users)})
        return users

    def create_user(self, body: UserCreate) -> UserProvisioned:
        self._lock(USER_CHANGES_LOCK)
        user = add_user(
            self.session,
            email=body.email,
            full_name=body.full_name or body.email,
            role=body.role,
            hashed_password="!unusable-invite-pending",
            password_set_at=None,
        )
        now = utc_now()
        expires_at = now + timedelta(hours=self.settings.invite_token_expire_hours)
        raw_token, _ = issue_account_token(
            self.session,
            user_id=user.id,
            purpose="invite",
            expires_at=expires_at,
            created_by=self.actor_id,
            now=now,
        )
        summary = UserSummary.model_validate(user)
        self._record(
            AdminAction.CREATE_USER,
            "user",
            {"after": summary.model_dump(mode="json"), "invite_expires_at": expires_at.isoformat()},
            entity_id=user.id,
        )
        sent = send_invite_email(
            self.settings, to_email=user.email, full_name=user.full_name, token=raw_token, expires_at=expires_at,
        )
        return UserProvisioned(
            **summary.model_dump(),
            invite_token=None if sent else raw_token,
            invite_expires_at=expires_at,
            invite_delivery="email" if sent else "manual_link",
        )

    def reissue_invite(self, user_id: int) -> UserProvisioned:
        self._lock(USER_CHANGES_LOCK)
        user = self.session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        if not user.is_active or user.password_set_at is not None:
            raise HTTPException(status_code=409, detail="Invite can only be reissued for active unactivated users")
        now = utc_now()
        expires_at = now + timedelta(hours=self.settings.invite_token_expire_hours)
        raw_token, _ = issue_account_token(
            self.session,
            user_id=user.id,
            purpose="invite",
            expires_at=expires_at,
            created_by=self.actor_id,
            now=now,
        )
        summary = UserSummary.model_validate(user)
        self._record(
            AdminAction.REISSUE_INVITE,
            "user",
            {"email": user.email, "invite_expires_at": expires_at.isoformat()},
            entity_id=user.id,
        )
        sent = send_invite_email(
            self.settings, to_email=user.email, full_name=user.full_name, token=raw_token, expires_at=expires_at,
        )
        return UserProvisioned(
            **summary.model_dump(),
            invite_token=None if sent else raw_token,
            invite_expires_at=expires_at,
            invite_delivery="email" if sent else "manual_link",
        )

    def issue_reset_link(self, user_id: int) -> ResetLinkResponse:
        self._lock(USER_CHANGES_LOCK)
        user = self.session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        if not user.is_active or user.password_set_at is None:
            raise HTTPException(status_code=409, detail="Password recovery requires an active activated user")
        now = utc_now()
        expires_at = now + timedelta(minutes=self.settings.password_reset_token_expire_minutes)
        # Preserve the administrative endpoint without issuing a credential that
        # could bypass the account owner's email OTP verification.
        invalidate_user_tokens(self.session, user.id, purpose="password_reset", now=now)
        if not send_password_recovery_guidance(
            self.settings, to_email=user.email, full_name=user.full_name,
        ):
            raise HTTPException(status_code=503, detail="Recovery email is temporarily unavailable")
        self._record(
            AdminAction.RESET_LINK,
            "user",
            {"email": user.email, "expires_at": expires_at.isoformat()},
            entity_id=user.id,
        )
        return ResetLinkResponse(
            user_id=user.id,
            email=user.email,
            reset_token=None,
            expires_at=expires_at,
            delivery="email",
        )

    def update_user(self, user_id: int, body: UserPatch) -> UserSummary:
        return self._change_user(user_id, AdminAction.UPDATE_USER, role=body.role, full_name=body.full_name)

    def delete_user(self, user_id: int) -> None:
        self._change_user(user_id, AdminAction.DELETE_USER, active=False)

    def reactivate_user(self, user_id: int) -> UserSummary:
        return self._change_user(user_id, AdminAction.REACTIVATE_USER, active=True)

    def _change_user(
        self,
        user_id: int,
        action: AdminAction,
        *,
        role: Role | None = None,
        full_name: str | None = None,
        active: bool | None = None,
    ) -> UserSummary:
        self._lock(USER_CHANGES_LOCK)
        user = self.session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        if role is not None and not user.is_active:
            raise HTTPException(status_code=409, detail="Cannot change the role of an inactive user")

        new_role = role if role is not None else user.role
        new_full_name = full_name if full_name is not None else user.full_name
        new_active = active if active is not None else user.is_active
        if user.role == "admin" and user.is_active and (new_role != "admin" or not new_active):
            another_admin = self.session.scalar(select(User.id).where(
                User.id != user_id, User.role == "admin", User.is_active == true(),
            ).limit(1))
            if another_admin is None:
                raise HTTPException(status_code=409, detail="The last active admin must stay active")

        role_changed = new_role != user.role
        name_changed = new_full_name != user.full_name
        active_changed = new_active != user.is_active
        if not (role_changed or name_changed or active_changed):
            return UserSummary.model_validate(user)

        before = UserSummary.model_validate(user)
        if role_changed or active_changed:
            user.auth_version += 1
        user.role = new_role
        user.full_name = new_full_name
        user.is_active = new_active

        if active_changed and not new_active:
            self.session.execute(
                update(AlertRule)
                .where(AlertRule.owner_id == user.id, AlertRule.is_active == true())
                .values(is_active=False)
            )
        if active_changed and not new_active:
            invalidate_user_tokens(self.session, user.id)

        after = UserSummary.model_validate(user)
        self._record(action, "user", {
            "before": before.model_dump(mode="json"),
            "after": after.model_dump(mode="json"),
        }, entity_id=user.id)
        return after

    def audit_logs(self, filters: AuditFilters) -> AuditPage:
        try:
            return self._audit_logs(filters)
        except SQLAlchemyError:
            logger.error("audit_log_read_failed", exc_info=True)
            raise

    def _audit_logs(self, filters: AuditFilters) -> AuditPage:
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

    def _rollback_candidate(self, model_family: str) -> ModelVersion | None:
        return self.session.scalar(
            select(ModelVersion)
            .where(
                ModelVersion.model_family == model_family,
                ModelVersion.stage == ARCHIVED,
                ModelVersion.rolled_back_at.is_(None),
            )
            .order_by(ModelVersion.promoted_at.desc(), ModelVersion.id.desc())
            .limit(1)
        )

    def list_models(self) -> list[ModelVersionSummary]:
        versions = self.session.scalars(
            select(ModelVersion).order_by(ModelVersion.trained_at.desc(), ModelVersion.id.desc()),
        ).all()
        candidates = {
            family: self._rollback_candidate(family)
            for family in {row.model_family for row in versions if row.stage == PRODUCTION}
        }
        items = [
            _model_summary(
                version,
                rollback_target_version=(
                    candidates[version.model_family].version
                    if version.stage == PRODUCTION and candidates.get(version.model_family) is not None
                    else None
                ),
            )
            for version in versions
        ]
        self._record(AdminAction.LIST_MODELS, "model_version", {"result_count": len(items)})
        return items

    def promote(self, version_id: int) -> ModelVersionSummary:
        self._lock("admin_model_promotion")
        version = self.session.get(ModelVersion, version_id)
        if version is None:
            raise HTTPException(status_code=404, detail="Model version not found")
        if version.stage not in (STAGING, ARCHIVED):
            raise HTTPException(status_code=409, detail="Only staging or archived model versions can be promoted")
        return self._activate(version, AdminAction.PROMOTE_MODEL)

    def rollback(self, active_id: int, target_version_id: int | None = None) -> ModelVersionSummary:
        self._lock("admin_model_promotion")
        current = self.session.get(ModelVersion, active_id)
        if current is None:
            raise HTTPException(status_code=404, detail="Model version not found")
        if current.stage != PRODUCTION:
            raise HTTPException(status_code=409, detail="Only the production model can be rolled back")
        if target_version_id is not None:
            previous = self.session.get(ModelVersion, target_version_id)
            if previous is None:
                raise HTTPException(status_code=404, detail="Target model version not found")
            if previous.model_family != current.model_family:
                raise HTTPException(status_code=422, detail="Rollback target must belong to the same model family")
            if previous.id == current.id or previous.stage != ARCHIVED:
                raise HTTPException(status_code=409, detail="Rollback target must be an archived model version")
        else:
            previous = self._rollback_candidate(current.model_family)
            if previous is None:
                raise HTTPException(status_code=409, detail="No previous production model is available")
        return self._activate(previous, AdminAction.ROLLBACK_MODEL, rolled_back_from=current)

    def _activate(
        self, version: ModelVersion, action: AdminAction, *, rolled_back_from: ModelVersion | None = None,
    ) -> ModelVersionSummary:
        from_stage = version.stage
        try:
            if version.model_family == US_BANKRUPTCY:
                loaded_artifact = load_registered_bankruptcy_release(version, self.settings)
                digest = loaded_artifact.digest
            else:
                loaded_artifact = load_registered_model(version, self.settings)
                digest = loaded_artifact.artifact_sha256
        except ModelArtifactError:
            logger.warning("model_activation_artifact_invalid version_id=%s", version.id, exc_info=True)
            raise HTTPException(status_code=409, detail="Model artifact is unavailable or does not match its registry entry") from None

        self._lock(USER_CHANGES_LOCK)
        now = self.session.execute(select(utc_timestamp())).scalar_one()
        previous = self.session.scalars(
            select(ModelVersion)
            .where(ModelVersion.model_family == version.model_family, ModelVersion.stage == PRODUCTION)
            .order_by(ModelVersion.id)
        ).all()
        for current in previous:
            current.stage = ARCHIVED
        if rolled_back_from is not None:
            rolled_back_from.rolled_back_at = now
        # Flush archived rows before setting PRODUCTION so the filtered unique index never sees two active rows.
        self.session.flush()
        version.stage = PRODUCTION
        version.rolled_back_at = None
        if action == AdminAction.PROMOTE_MODEL or version.promoted_at is None:
            version.promoted_at = now
        version.promoted_by = self.actor_id
        version.artifact_sha256 = digest
        self.session.flush()
        next_candidate = self._rollback_candidate(version.model_family)
        result = _model_summary(
            version,
            rollback_target_version=next_candidate.version if next_candidate is not None else None,
        )
        self._record(action, "model_version", {
            "version": version.version,
            "model_family": version.model_family,
            "from_stage": from_stage,
            "to_stage": PRODUCTION,
            "artifact_sha256": digest,
            "previous_production_versions": [current.version for current in previous],
        }, entity_id=version.id)
        if version.model_family == US_BANKRUPTCY:
            publish_bankruptcy_model(self.state, result.id, loaded_artifact)
        else:
            publish_model(self.state, result.id, loaded_artifact)
            try:
                self.state.redis.set(CACHE_GENERATION_KEY, uuid4().hex)
            except RedisError:
                logger.warning("portfolio_cache_invalidation_failed", exc_info=True)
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
