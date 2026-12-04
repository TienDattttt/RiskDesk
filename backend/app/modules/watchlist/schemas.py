from datetime import UTC, datetime
from enum import StrEnum
from functools import partial
from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

from app.modules.companies.schemas import AnnualScore


MAX_SQL_ID = 2_147_483_647
Assignee = Annotated[int, Field(strict=True, ge=1, le=MAX_SQL_ID)]


def validate_nvarchar(value: str, *, max_units: int | None = None) -> str:
    try:
        units = len(value.encode("utf-16-le")) // 2
    except UnicodeEncodeError as exc:
        raise ValueError("Text must contain valid Unicode") from exc
    if max_units is not None and units > max_units:
        raise ValueError(f"Text exceeds {max_units} UTF-16 code units")
    return value


WatchlistName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255),
    AfterValidator(partial(validate_nvarchar, max_units=255)),
]
Ticker = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=20),
    AfterValidator(partial(validate_nvarchar, max_units=20)),
]
UnicodeText = Annotated[str, AfterValidator(validate_nvarchar)]


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


UtcTimestamp = Annotated[datetime, AfterValidator(as_utc)]


class ItemStatus(StrEnum):
    NEW = "new"
    UNDER_REVIEW = "under_review"
    RESOLVED = "resolved"
    MONITORING = "monitoring"


class WatchlistCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: WatchlistName
    description: UnicodeText | None = None


class WatchlistPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: WatchlistName | None = None
    description: UnicodeText | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        if not self.model_fields_set or ("name" in self.model_fields_set and self.name is None):
            raise ValueError("Supply a non-null name or a description")
        return self


class WatchlistItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticker: Ticker
    note: UnicodeText | None = None
    status: ItemStatus = ItemStatus.NEW
    assigned_to: Assignee | None = None


class WatchlistItemPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: UnicodeText | None = None
    status: ItemStatus | None = None
    assigned_to: Assignee | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        if not self.model_fields_set or ("status" in self.model_fields_set and self.status is None):
            raise ValueError("Supply a note, a non-null status or an assignee")
        return self


class WatchlistSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    owner_id: int
    created_at: UtcTimestamp
    is_active: bool
    item_count: int = 0
    high_risk_count: int = 0
    medium_risk_count: int = 0
    low_risk_count: int = 0
    unread_alert_count: int = 0


class ScorePoint(BaseModel):
    year: int
    score: float | None = None


class WatchlistItemResponse(BaseModel):
    id: int
    watchlist_id: int
    company_id: int
    ticker: str
    company_name: str
    note: str | None
    status: str
    assigned_to: int | None
    added_at: UtcTimestamp
    updated_at: UtcTimestamp


class ScoreSnapshot(AnnualScore):
    scored_at: UtcTimestamp


class AssignedWatchlistItem(WatchlistItemResponse):
    watchlist_name: str
    owner_id: int
    owner_name: str
    latest_score: ScoreSnapshot | None = None


class ScoreComparison(BaseModel):
    latest_score: ScoreSnapshot | None
    previous_score: ScoreSnapshot | None
    score_delta: float | None
    score_changed: bool
    risk_level_changed: bool
    basis_changed: bool = False


class WatchlistAlert(BaseModel):
    id: int
    rule_id: int
    rule_name: str
    severity: str
    triggered_at: UtcTimestamp
    is_read: bool
    payload: JsonValue


class WatchlistItemDetail(WatchlistItemResponse, ScoreComparison):
    new_alerts: list[WatchlistAlert]
    recent_scores: list[ScorePoint] = Field(default_factory=list)


class WatchlistDetail(WatchlistSummary):
    previous_viewed_at: UtcTimestamp | None
    viewed_at: UtcTimestamp
    items: list[WatchlistItemDetail]


class ScoreChange(ScoreComparison):
    company_id: int
    ticker: str
    company_name: str


class WatchlistChanges(BaseModel):
    watchlist_id: int
    since: UtcTimestamp | None
    observed_at: UtcTimestamp
    items: list[ScoreChange]
