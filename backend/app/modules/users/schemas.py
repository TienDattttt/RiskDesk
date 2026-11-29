from functools import partial
from re import fullmatch
from typing import Annotated, Literal

from pydantic import AfterValidator, SecretStr, StringConstraints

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
    if not 1 <= size <= 72 or "\x00" in password:
        raise ValueError("Password must contain 1 to 72 UTF-8 bytes and no null character")
    return value


Email = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255), AfterValidator(normalize_email),
]
Password = Annotated[SecretStr, AfterValidator(validate_password)]
