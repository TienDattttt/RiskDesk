from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import CurrentUser, DBSession, unauthorized
from app.modules.audit.middleware import audit_action
from app.modules.auth.schemas import LoginRequest, RegistrationRequest, RegistrationStatus, TokenResponse, UserInfo
from app.modules.auth.service import AuthService
from app.modules.users.models import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login")
@audit_action("login")
def login(credentials: LoginRequest, request: Request, session: DBSession) -> TokenResponse:
    settings = request.app.state.settings
    service = AuthService(session, settings)
    user = service.authenticate(credentials.email, credentials.password)
    if user is None:
        raise unauthorized("Invalid email or password")

    request.state.user_id = user.id
    return _token_response(service, user)


@router.get("/register")
def registration_status(request: Request) -> RegistrationStatus:
    return RegistrationStatus(enabled=request.app.state.settings.self_registration_enabled)


def require_self_registration(request: Request) -> None:
    if not request.app.state.settings.self_registration_enabled:
        raise HTTPException(status_code=403, detail="Self-registration is disabled")


@router.post("/register", status_code=201, dependencies=[Depends(require_self_registration)])
@audit_action("register")
def register(registration: RegistrationRequest, request: Request, session: DBSession) -> TokenResponse:
    service = AuthService(session, request.app.state.settings)
    user = service.register_viewer(registration)
    result = _token_response(service, user)
    session.commit()
    request.state.user_id = result.user_info.id
    return result


def _token_response(service: AuthService, user: User) -> TokenResponse:
    return TokenResponse(
        access_token=service.create_access_token(user),
        expires_in=service.settings.jwt_access_token_expire_minutes * 60,
        user_info=UserInfo.model_validate(user),
    )


@router.get("/me")
def me(user: CurrentUser) -> UserInfo:
    return UserInfo.model_validate(user)
