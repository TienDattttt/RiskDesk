from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from jose import jwt
from jose.exceptions import ExpiredSignatureError, JWTClaimsError
from passlib.context import CryptContext

from app.core.config import Settings

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "financial-distress"
JWT_AUDIENCE = "financial-distress-api"
_password_context = CryptContext(schemes=["bcrypt"], bcrypt__truncate_error=True)


@dataclass(frozen=True)
class AccessToken:
    subject: str
    auth_version: int
    jti: str
    expires_at: int

    @property
    def revocation_key(self) -> str:
        return f"auth:revoked:{self.jti}"


def hash_password(password: str) -> str:
    return _password_context.hash(password)


def verify_password(password: str, hashed_password: str | None) -> bool:
    try:
        if len(password.encode("utf-8")) > 72:
            return False
        # A missing hash triggers a dummy bcrypt verification for unknown users.
        return _password_context.verify(password, hashed_password)
    except ValueError:
        return False


def create_access_token(subject: str, settings: Settings, *, auth_version: int = 0) -> str:
    if not subject:
        raise ValueError("Token subject must be non-empty")
    now = datetime.now(UTC)
    claims = {
        "sub": subject,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_access_token_expire_minutes),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "av": auth_version,
        "jti": uuid4().hex,
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> AccessToken:
    claims = jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=[JWT_ALGORITHM],
        issuer=JWT_ISSUER,
        audience=JWT_AUDIENCE,
        options={
            "require_sub": True,
            "require_exp": True,
            "require_iat": True,
            "require_iss": True,
            "require_aud": True,
            "require_jti": True,
        },
    )
    expires_at = int(claims["exp"])
    if datetime.now(UTC).timestamp() >= expires_at:
        raise ExpiredSignatureError("Signature has expired.")
    version = claims.get("av")
    if type(version) is not int or version < 0:
        raise JWTClaimsError("Invalid account authentication version.")
    if not claims["jti"].strip():
        raise JWTClaimsError("Invalid token identifier.")
    return AccessToken(claims["sub"], version, claims["jti"], expires_at)
