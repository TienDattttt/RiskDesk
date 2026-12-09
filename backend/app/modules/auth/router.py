import json
from hashlib import sha256

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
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
    RequestPasswordOtp,
    VerifyPasswordOtp,
    PasswordOtpGrant,
    LoginRequest,
    RegistrationRequest,
    RegistrationStatus,
    ResetPasswordRequest,
    TokenResponse,
    UserInfo,
)
from app.modules.auth.service import AuthService
from app.modules.auth.otp import PasswordOtpStore, invalid_otp
from app.core.mailer import send_password_otp_email
from app.core.security import verify_password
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


def _otp_limits(request: Request, action: str, identity: str | None = None):
    peer = client_ip(request, request.app.state.settings.trusted_proxies)
    redis = request.app.state.redis
    enforce_rate_limit(redis, rate_limit_key(f"password-otp-{action}-ip", peer), 30, 300, fail_closed=True)
    if identity is not None:
        limit, window = (5, 60) if action == "issue" else (30, 300)
        enforce_rate_limit(redis, rate_limit_key(f"password-otp-{action}-account", identity), limit, window, fail_closed=True)
        enforce_rate_limit(redis, rate_limit_key(f"password-otp-{action}-ip-account", f"{peer}:{identity}"), min(10, limit), window, fail_closed=True)


def _otp_store(request):
    return PasswordOtpStore(request.app.state.redis, request.app.state.settings)


def _otp_response(challenge, expires_in, resend_after):
    return ForgotPasswordResponse(
        message="If an eligible account exists, a verification code will be sent to its email address.",
        challenge_id=challenge, expires_in=expires_in, resend_after=resend_after,
    )


def _deliver_background(settings, store, challenge, delivery):
    # No plaintext credential is persisted in a job broker. This task is in-process.
    try:
        sent = send_password_otp_email(settings, **delivery)
    except Exception:
        sent = False
    if not sent:
        try:
            store.invalidate(challenge)
        except HTTPException:
            pass  # Redis still fails closed during verification; no secrets in logs.


@router.post("/change-password/request-otp")
@audit_action("auth.change_password_request_otp")
def request_change_password_otp(body: RequestPasswordOtp, request: Request, user: CurrentUser,
                                token: TokenClaims, session: DBSession) -> ForgotPasswordResponse:
    _otp_limits(request, "issue", str(user.id))
    if user.password_set_at is None or not verify_password(body.current_password.get_secret_value(), user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    store = _otp_store(request)
    challenge, delivery, expires_in, resend_after = AuthService(session, request.app.state.settings).request_password_otp(
        store, email=user.email.casefold(), user=user, binding=token.jti)
    if delivery is None:
        raw = store._call('get', store.challenge_key(challenge))
        pending = json.loads(raw) if raw else None
        attempts = store._call('get', store.account_key(user.email, 'change_password') + ':attempts')
        if (pending is None or pending['user_id'] != user.id or pending['binding'] != token.jti or int(attempts or 0) >= 5):
            raise HTTPException(status_code=429, detail="Please wait before requesting another verification code",
                                headers={"Retry-After": str(max(1, resend_after))})
    if delivery is not None:
        try:
            sent = send_password_otp_email(request.app.state.settings, **delivery)
        except Exception:
            sent = False
        if not sent:
            store.invalidate(challenge)
            raise HTTPException(status_code=503, detail="Verification email is temporarily unavailable")
    return _otp_response(challenge, expires_in, resend_after)


def _verify_password_otp(body, request, *, purpose, binding, user=None):
    _otp_limits(request, "verify")
    store = _otp_store(request)
    raw = store._call('get', store.challenge_key(body.challenge_id))
    if raw:
        data = json.loads(raw)
        _otp_limits(request, "verify-account", data['account'])
        if user is not None and data['user_id'] != user.id:
            raise invalid_otp()
    grant = store.verify(body.challenge_id, body.otp.get_secret_value(), purpose=purpose, binding=binding)
    return PasswordOtpGrant(verification_token=grant)


@router.post("/password-reset/verify-otp")
@audit_action("auth.password_reset_verify_otp")
def verify_reset_otp(body: VerifyPasswordOtp, request: Request) -> PasswordOtpGrant:
    return _verify_password_otp(body, request, purpose="password_reset", binding="")


@router.post("/change-password/verify-otp")
@audit_action("auth.change_password_verify_otp")
def verify_change_otp(body: VerifyPasswordOtp, request: Request, user: CurrentUser,
                      token: TokenClaims) -> PasswordOtpGrant:
    return _verify_password_otp(body, request, purpose="change_password", binding=token.jti, user=user)


@router.post("/change-password", status_code=204)
@audit_action("auth.change_password")
def change_password(body: ChangePasswordRequest, request: Request, user: CurrentUser,
                    token: TokenClaims, session: DBSession) -> None:
    _otp_limits(request, "save", str(user.id))
    AuthService(session, request.app.state.settings).complete_password_otp(
        _otp_store(request), body, user=user, binding=token.jti)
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
def forgot_password(body: ForgotPasswordRequest, request: Request, session: DBSession,
                    background_tasks: BackgroundTasks) -> ForgotPasswordResponse:
    _otp_limits(request, "issue", body.email)
    store = _otp_store(request)
    challenge, delivery, expires_in, resend_after = AuthService(session, request.app.state.settings).request_password_otp(store, email=body.email)
    if delivery is not None:
        background_tasks.add_task(_deliver_background, request.app.state.settings, store, challenge, delivery)
    return _otp_response(challenge, expires_in, resend_after)


@router.post("/reset-password", status_code=204)
@audit_action("auth.reset_password")
def reset_password(body: ResetPasswordRequest, request: Request, session: DBSession) -> None:
    _otp_limits(request, "save")
    user_id = AuthService(session, request.app.state.settings).complete_password_otp(_otp_store(request), body)
    session.commit()
    request.state.user_id = user_id
