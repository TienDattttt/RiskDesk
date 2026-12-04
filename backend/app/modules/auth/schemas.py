from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, model_validator

from app.modules.users.schemas import Email, Name, Password, UserInfo

__all__ = [
    "ActivateInviteRequest",
    "ChangePasswordRequest",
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


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: Annotated[SecretStr, Field(min_length=1, max_length=72)]
    new_password: Password

    @model_validator(mode="after")
    def require_distinct_password(self) -> Self:
        if self.new_password.get_secret_value() == self.current_password.get_secret_value():
            raise ValueError("New password must differ from current password")
        return self


class ActivateInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: TokenString
    new_password: Password


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email


class ForgotPasswordResponse(BaseModel):
    message: str
    debug_reset_token: str | None = None


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: TokenString
    new_password: Password


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user_info: UserInfo
