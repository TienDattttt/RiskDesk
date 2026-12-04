from functools import partial
from re import fullmatch
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, SecretStr, StringConstraints

from app.modules.watchlist.schemas import validate_nvarchar


Role = Literal["admin", "analyst", "viewer"]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255),
    AfterValidator(partial(validate_nvarchar, max_units=255)),
]


def normalize_email(value: str) -> str:
    email = value.lower()
    if not email.isprintable() or not fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", email):
        raise ValueError("Enter a valid email address")
    return validate_nvarchar(email, max_units=255)


def validate_password(value: SecretStr) -> SecretStr:
    password = value.get_secret_value()
    try:
        size = len(password.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise ValueError("Password must contain valid Unicode") from exc
    if (
        len(password) < 8
        or not 8 <= size <= 72
        or "\x00" in password
        or not password.strip()
        or len(set(password)) < 2
    ):
        raise ValueError(
            "Password must contain at least 8 characters (8 to 72 UTF-8 bytes), "
            "at least 2 distinct characters, be nonblank, and contain no null character"
        )
    return value


Email = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255), AfterValidator(normalize_email),
]
Password = Annotated[SecretStr, AfterValidator(validate_password)]


class UserInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: Role


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Name


class AssignableUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    role: Role
