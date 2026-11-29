import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.db.session import create_database_engine


def test_backend_rejects_sqlite_urls():
    with pytest.raises(ValidationError, match=r"mssql\+pyodbc"):
        Settings(database_url="sqlite://")
    with pytest.raises(ValueError, match=r"mssql\+pyodbc"):
        create_database_engine("sqlite://")


def test_database_url_validation_does_not_disclose_password():
    with pytest.raises(ValidationError, match=r"mssql\+pyodbc") as error:
        Settings(database_url="postgresql://u:testpass@db/data")
    assert "testpass" not in str(error.value)


def test_development_jwt_secret_is_random_and_explicit_empty_value_is_rejected():
    first = Settings(_env_file=None).jwt_secret.get_secret_value()
    second = Settings(_env_file=None).jwt_secret.get_secret_value()
    assert len(first) >= 32 and first != second
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, jwt_secret="")
