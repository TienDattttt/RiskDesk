from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictBool, StringConstraints, model_validator

from app.api.date_range import DateRange
from app.modules.users.schemas import Email, Name, Role
from app.modules.watchlist.schemas import MAX_SQL_ID, UtcTimestamp


AuditLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
DeliveryChannel = Literal["email", "manual_link"]


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    role: Role
    full_name: Name | None = None


class UserPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role | None = None
    full_name: Name | None = None

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> Self:
        if self.role is None and self.full_name is None:
            raise ValueError("Provide at least one field to update")
        return self


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: Role
    is_active: bool
    password_set: bool
    created_at: UtcTimestamp


class UserProvisioned(UserSummary):
    invite_token: str | None = None
    invite_expires_at: UtcTimestamp
    invite_delivery: DeliveryChannel


class ResetLinkResponse(BaseModel):
    user_id: int
    email: str
    reset_token: str | None = None
    expires_at: UtcTimestamp
    delivery: DeliveryChannel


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
    model_family: str = "vn_distress"
    stage: str
    metrics: JsonValue
    feature_names: JsonValue
    threshold: float
    trained_at: UtcTimestamp
    promoted_at: UtcTimestamp | None
    promoted_by: int | None
    artifact_sha256: str
    rolled_back_at: UtcTimestamp | None = None
    rollback_target_version: str | None = None


class RollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_version_id: int | None = Field(default=None, strict=True, ge=1, le=MAX_SQL_ID)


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
