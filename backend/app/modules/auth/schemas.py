from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from app.modules.users.schemas import Email, Name, Password, UserInfo

__all__ = [
    "ActivateInviteRequest",
    "ChangePasswordRequest",
    "RequestPasswordOtp",
    "VerifyPasswordOtp",
    "PasswordOtpGrant",
    "ForgotPasswordRequest",
    "ForgotPasswordResponse",
    "LoginRequest",
    "RegistrationRequest",
    "RegistrationStatus",
    "ResetPasswordRequest",
    "TokenResponse",
    "UserInfo",
]


TokenString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class LoginRequest(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    password: Annotated[str, Field(min_length=1, max_length=72)]


class RegistrationStatus(BaseModel):
    enabled: bool


class RegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    full_name: Name
    password: Password


class RequestPasswordOtp(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: Annotated[SecretStr, Field(min_length=1, max_length=72)]


class VerifyPasswordOtp(BaseModel):
    model_config = ConfigDict(extra="forbid")
    challenge_id: Annotated[str, StringConstraints(min_length=32, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")]
    otp: Annotated[SecretStr, Field(min_length=6, max_length=6)]


class PasswordOtpGrant(BaseModel):
    verification_token: str
    expires_in: int = 300


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verification_token: Annotated[SecretStr, Field(min_length=32, max_length=128)]
    new_password: Password


class ActivateInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: TokenString
    new_password: Password


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email


class ForgotPasswordResponse(BaseModel):
    message: str
    challenge_id: str
    expires_in: int = 300
    resend_after: int = 60


class ResetPasswordRequest(ChangePasswordRequest):
    pass


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user_info: UserInfo
