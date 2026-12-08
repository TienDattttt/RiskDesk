from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, true

from app.api.deps import DBSession, require_role, unauthorized
from app.db.session import acquire_transaction_lock
from app.modules.audit.middleware import audit_action
from app.modules.users.models import User
from app.modules.users.schemas import AssignableUser, ProfilePatch, UserInfo
from app.modules.users.service import user_lock_name


router = APIRouter(prefix="/api/v1/users", tags=["users"])

AnySignedInUser = Annotated[User, Depends(require_role("viewer", "analyst", "admin"))]
AssignableRequester = Annotated[User, Depends(require_role("viewer", "analyst", "admin"))]


@router.patch("/me")
@audit_action("user.update_profile")
def update_my_profile(
    body: ProfilePatch, user: AnySignedInUser, session: DBSession,
) -> UserInfo:
    auth_version = user.auth_version
    if not acquire_transaction_lock(session, user_lock_name(user.id)):
        raise HTTPException(status_code=503, detail="Another account change is in progress")
    account = session.get(User, user.id, populate_existing=True)
    if account is None or not account.is_active or account.auth_version != auth_version:
        raise unauthorized()
    if account.full_name != body.full_name:
        account.full_name = body.full_name
        session.commit()
    return UserInfo.model_validate(account)


@router.get("/assignable")
@audit_action("user.list_assignable", failures_only=True)
def list_assignable_users(session: DBSession, _actor: AssignableRequester) -> list[AssignableUser]:
    users = session.scalars(
        select(User)
        .where(User.is_active == true(), User.role.in_(("viewer", "analyst", "admin")))
        .order_by(User.full_name, User.id)
    ).all()
    return [AssignableUser.model_validate(user) for user in users]
