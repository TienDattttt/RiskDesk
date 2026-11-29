from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictBool, StringConstraints, model_validator

from app.api.date_range import DateRange
from app.modules.users.schemas import Email, Name, Password, Role
from app.modules.watchlist.schemas import MAX_SQL_ID, UtcTimestamp


AuditLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    password: Password
    role: Role
    full_name: Name | None = None


class UserPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role | None = None
    is_active: StrictBool | None = None
    password: Password | None = None

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if not self.model_fields_set or any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Supply at least one non-null field")
        return self


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: UtcTimestamp


class AuditFilters(DateRange):
    user_id: Annotated[int, Field(ge=1, le=MAX_SQL_ID)] | None = None
    action: AuditLabel | None = None
    entity_type: AuditLabel | None = None
    page: int = Field(default=1, ge=1, le=21_474_836)
    page_size: int = Field(default=20, ge=1, le=100)
    snapshot_id: Annotated[int, Field(ge=0, le=9_223_372_036_854_775_807)] | None = None


class AuditEvent(BaseModel):
    id: int
    user_id: int | None
    action: str
    entity_type: str
    entity_id: str | None
    payload: JsonValue
    created_at: UtcTimestamp
    request_id: str | None


class AuditPage(BaseModel):
    items: list[AuditEvent]
    page: int
    page_size: int
    total: int
    snapshot_id: int


class ModelVersionSummary(BaseModel):
    id: int
    version: str
    stage: str
    metrics: JsonValue
    feature_names: JsonValue
    threshold: float
    trained_at: UtcTimestamp
    promoted_at: UtcTimestamp | None
    promoted_by: int | None
    artifact_sha256: str | None


class BatchScoringRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: int = Field(strict=True, ge=1, le=9999)
    model_version_id: int | None = Field(default=None, strict=True, ge=1, le=MAX_SQL_ID)
    overwrite: StrictBool = False


class JobAccepted(BaseModel):
    task_id: UUID


class JobStatus(JobAccepted):
    status: str
    result: dict[str, JsonValue] | None = None
    error: str | None = None
