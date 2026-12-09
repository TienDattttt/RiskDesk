from functools import lru_cache
from ipaddress import ip_network
from pathlib import Path
from secrets import token_hex
from typing import Literal, Self

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.db.session import sql_server_url

DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parents[3]
    / "release" / "runtime" / "financial_distress_model.joblib"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True,
        populate_by_name=True,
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
    env: Literal["development", "test", "staging", "production"] = Field(
        default="development", validation_alias=AliasChoices("ENV", "APP_ENV"),
    )
    enable_api_docs: bool = False
    enable_self_registration: bool | None = None
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    trusted_proxies: list[str] = Field(default_factory=list)
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = Field(default=None, repr=False)
    smtp_password_file: Path | None = Field(default=None, repr=False)
    smtp_from_email: str | None = None
    smtp_from_name: str = "RiskDesk"
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_timeout_seconds: float = Field(default=10.0, gt=0)
    app_public_url: str | None = None
    invite_token_expire_hours: int = Field(default=72, gt=0)
    password_reset_token_expire_minutes: int = Field(default=30, gt=0)

    @property
    def smtp_configured(self) -> bool:
        sender = self.smtp_from_email or self.smtp_username
        return bool(self.smtp_host and self.smtp_host.strip() and sender and sender.strip())

    @field_validator("trusted_proxies")
    @classmethod
    def validate_trusted_proxies(cls, values: list[str]) -> list[str]:
        return [str(ip_network(value, strict=False)) for value in values]

    @field_validator("enable_self_registration", mode="before")
    @classmethod
    def normalize_enable_self_registration(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def self_registration_enabled(self) -> bool:
        if self.enable_self_registration is not None:
            return self.enable_self_registration
        return self.env in {"development", "test"}

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, url: str) -> str:
        sql_server_url(url)
        return url

    @model_validator(mode="after")
    def validate_deployment(self) -> Self:
        if "enable_api_docs" not in self.model_fields_set:
            self.enable_api_docs = self.env in {"development", "test"}
        if "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must list explicit origins")
        secret = self.jwt_secret.get_secret_value()
        if not secret.strip():
            raise ValueError("JWT_SECRET must not be empty")
        if self.env in {"staging", "production"}:
            required = {"database_url", "redis_url"}
            if not required.issubset(self.model_fields_set):
                raise ValueError("DATABASE_URL and REDIS_URL are required for deployment")
            if not self.database_url.strip() or not self.redis_url.strip():
                raise ValueError("DATABASE_URL and REDIS_URL must not be empty")
            if "jwt_secret" not in self.model_fields_set or len(secret.encode()) < 32:
                raise ValueError("JWT_SECRET must be a unique secret of at least 32 bytes")
        if self.smtp_password_file and self.smtp_password and self.smtp_password.get_secret_value():
            raise ValueError("Use only one SMTP credential source")
        if self.env == "production" and self.smtp_configured and not (self.smtp_use_tls or self.smtp_use_ssl):
            raise ValueError("Production SMTP requires verified TLS")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
