from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.core.security import AccessToken, decode_access_token
from app.db.session import get_db_session as get_db_session
from app.modules.users.models import User

DBSession = Annotated[Session, Depends(get_db_session, scope="function")]
_bearer = HTTPBearer(auto_error=False)


def unauthorized(detail: str = "Missing or invalid access token") -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def get_access_token(
    request: Request,
    token: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AccessToken:
    if token is None:
        raise unauthorized()
    try:
        claims = decode_access_token(token.credentials, request.app.state.settings)
    except (JWTError, ValueError, TypeError, OverflowError):
        raise unauthorized() from None
    try:
        revoked = request.app.state.redis.exists(claims.revocation_key)
    except RedisError:
        raise HTTPException(status_code=503, detail="Session verification is temporarily unavailable") from None
    if revoked:
        raise unauthorized()
    return claims


TokenClaims = Annotated[AccessToken, Depends(get_access_token)]


def get_current_user(request: Request, token: TokenClaims, session: DBSession) -> User:
    try:
        user_id = int(token.subject)
    except ValueError:
        raise unauthorized() from None
    if not 0 < user_id <= 2_147_483_647:  # users.id is a SQL Server INT.
        raise unauthorized()

    user = session.get(User, user_id)
    if user is None or not user.is_active or user.auth_version != token.auth_version:
        raise unauthorized()
    request.state.user_id = user.id
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*roles: str) -> Callable[[User], User]:
    def authorize(user: CurrentUser) -> User:
        # Historical viewers are members; stored role codes remain rollback compatible.
        effective_role = "analyst" if user.role == "viewer" else user.role
        if user.role not in roles and effective_role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user

    return authorize
