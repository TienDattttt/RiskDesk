from functools import lru_cache
from pathlib import Path
from secrets import token_hex
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.db.session import sql_server_url

DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parents[3]
    / "release" / "runtime" / "financial_distress_model.joblib"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True,
    )

    database_url: str = Field(
        default="mssql+pyodbc://mssql:1433/fin_distress"
        "?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes",
        repr=False,
    )
    redis_url: str = Field(default="redis://redis:6379/0", repr=False)
    jwt_secret: SecretStr = Field(default_factory=lambda: SecretStr(token_hex(48)))
    jwt_access_token_expire_minutes: int = Field(default=15, gt=0)
    model_path: Path = DEFAULT_MODEL_PATH
    bankruptcy_release_path: Path = DEFAULT_MODEL_PATH.parent.parent / 'bankruptcy'
    model_artifacts_dir: Path | None = None
    reports_storage_path: Path = Path("storage/reports")
    reports_retention_days: int = Field(default=30, ge=1, le=36500)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    env: Literal["development", "test", "staging", "production"] = "development"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    @property
    def self_registration_enabled(self) -> bool:
        return self.env in {"development", "test"}

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, url: str) -> str:
        sql_server_url(url)
        return url

    @model_validator(mode="after")
    def validate_deployment(self) -> Self:
        if "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must list explicit origins")
        secret = self.jwt_secret.get_secret_value()
        if not secret.strip():
            raise ValueError("JWT_SECRET must not be empty")
        if self.env in {"staging", "production"}:
            required = {"database_url", "redis_url"}
            if not required.issubset(self.model_fields_set):
                raise ValueError("DATABASE_URL and REDIS_URL are required for deployment")
            if "jwt_secret" not in self.model_fields_set or len(secret.encode()) < 32:
                raise ValueError("JWT_SECRET must be a unique secret of at least 32 bytes")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
