from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException, Request
from redis.exceptions import RedisError

from app.api.deps import CurrentUser, DBSession, TokenClaims, unauthorized
from app.core.client_ip import client_ip
from app.core.rate_limit import enforce_rate_limit, rate_limit_key
from app.modules.audit.middleware import audit_action
from app.modules.auth.schemas import (
    ActivateInviteRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    RegistrationRequest,
    RegistrationStatus,
    ResetPasswordRequest,
    TokenResponse,
    UserInfo,
)
from app.modules.auth.service import AuthService
from app.modules.users.models import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login")
@audit_action("login")
def login(credentials: LoginRequest, request: Request, session: DBSession) -> TokenResponse:
    peer = client_ip(request, request.app.state.settings.trusted_proxies)
    email_key = credentials.email.strip().casefold()
    request.state.login_audit = {
        "client_ip": peer,
        "email_sha256_prefix": sha256(email_key.encode("utf-8")).hexdigest()[:12],
    }
    enforce_rate_limit(request.app.state.redis, rate_limit_key("login-ip", peer), 10, 60, fail_closed=True)
    enforce_rate_limit(
        request.app.state.redis,
        rate_limit_key("login-ip-email", f"{peer}:{email_key}"),
        5,
        60,
        fail_closed=True,
    )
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
    peer = client_ip(request, request.app.state.settings.trusted_proxies)
    enforce_rate_limit(request.app.state.redis, rate_limit_key("register-ip", peer), 5, 60, fail_closed=True)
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


@router.post("/logout", status_code=204)
@audit_action("auth.logout")
def logout(request: Request, _user: CurrentUser, token: TokenClaims) -> None:
    try:
        request.app.state.redis.set(token.revocation_key, "1", exat=token.expires_at)
    except RedisError:
        raise HTTPException(status_code=503, detail="Session revocation is temporarily unavailable") from None


@router.post("/change-password", status_code=204)
@audit_action("auth.change_password")
def change_password(body: ChangePasswordRequest, request: Request, user: CurrentUser, session: DBSession) -> None:
    peer = client_ip(request, request.app.state.settings.trusted_proxies)
    enforce_rate_limit(
        request.app.state.redis, rate_limit_key("change-password-user", str(user.id)), 5, 60, fail_closed=True,
    )
    enforce_rate_limit(
        request.app.state.redis, rate_limit_key("change-password-ip", peer), 10, 60, fail_closed=True,
    )
    service = AuthService(session, request.app.state.settings)
    service.change_password(user, body)
    session.commit()


@router.post("/activate-invite")
@audit_action("auth.activate_invite")
def activate_invite(body: ActivateInviteRequest, request: Request, session: DBSession) -> TokenResponse:
    peer = client_ip(request, request.app.state.settings.trusted_proxies)
    enforce_rate_limit(
        request.app.state.redis, rate_limit_key("activate-invite-ip", peer), 10, 60, fail_closed=True,
    )
    service = AuthService(session, request.app.state.settings)
    user = service.activate_invite(body)
    result = _token_response(service, user)
    session.commit()
    request.state.user_id = result.user_info.id
    return result


@router.post("/forgot-password")
@audit_action("auth.forgot_password")
def forgot_password(body: ForgotPasswordRequest, request: Request, session: DBSession) -> ForgotPasswordResponse:
    peer = client_ip(request, request.app.state.settings.trusted_proxies)
    enforce_rate_limit(
        request.app.state.redis, rate_limit_key("forgot-password-ip", peer), 10, 60, fail_closed=True,
    )
    enforce_rate_limit(
        request.app.state.redis,
        rate_limit_key("forgot-password-ip-email", f"{peer}:{body.email}"),
        5,
        60,
        fail_closed=True,
    )
    service = AuthService(session, request.app.state.settings)
    user_id, debug_token = service.request_password_reset(body.email)
    if user_id is not None:
        request.state.user_id = user_id
    return ForgotPasswordResponse(
        message="If an eligible account exists, password reset instructions have been issued.",
        debug_reset_token=debug_token,
    )


@router.post("/reset-password", status_code=204)
@audit_action("auth.reset_password")
def reset_password(body: ResetPasswordRequest, request: Request, session: DBSession) -> None:
    peer = client_ip(request, request.app.state.settings.trusted_proxies)
    enforce_rate_limit(
        request.app.state.redis, rate_limit_key("reset-password-ip", peer), 10, 60, fail_closed=True,
    )
    service = AuthService(session, request.app.state.settings)
    user_id = service.reset_password(body)
    session.commit()
    request.state.user_id = user_id
