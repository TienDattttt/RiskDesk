from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictBool, field_validator, model_validator

from app.api.date_range import DateRange
from app.modules.watchlist.schemas import MAX_SQL_ID, UtcTimestamp, WatchlistName


class RuleType(StrEnum):
    SCORE_THRESHOLD = "score_threshold"
    SCORE_CHANGE = "score_change"
    RISK_LEVEL_CHANGE = "risk_level_change"
    MISSING_DATA = "missing_data"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


SqlId = Annotated[int, Field(strict=True, ge=1, le=MAX_SQL_ID)]
Probability = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]


class WatchlistScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    watchlist_id: SqlId


Scope = Literal["all"] | WatchlistScope


class RuleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Severity = Severity.INFO


class ScoreThresholdConfig(RuleConfig):
    threshold: Probability


class ScoreChangeConfig(ScoreThresholdConfig):
    direction: Literal["absolute", "increase"] = "absolute"


RiskTransition = Literal["low->high", "medium->high", "low->medium"]
DEFAULT_RISK_TRANSITIONS: tuple[RiskTransition, ...] = ("low->high", "medium->high")


class RiskLevelChangeConfig(RuleConfig):
    transitions: list[RiskTransition] = Field(
        default_factory=lambda: list(DEFAULT_RISK_TRANSITIONS), min_length=1,
    )

    @field_validator("transitions")
    @classmethod
    def deduplicate_transitions(cls, values: list[RiskTransition]) -> list[RiskTransition]:
        return list(dict.fromkeys(values))


CONFIG_MODELS = {
    RuleType.SCORE_THRESHOLD: ScoreThresholdConfig,
    RuleType.SCORE_CHANGE: ScoreChangeConfig,
    RuleType.RISK_LEVEL_CHANGE: RiskLevelChangeConfig,
    RuleType.MISSING_DATA: RuleConfig,
}


def validate_rule_config(rule_type: RuleType, config: object, watchlist_id: int | None) -> RuleConfig:
    if rule_type == RuleType.MISSING_DATA and watchlist_id is None:
        raise ValueError("missing_data requires a watchlist scope")
    return CONFIG_MODELS[rule_type].model_validate(config)


class RuleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: WatchlistName
    rule_type: RuleType
    config: dict[str, JsonValue]
    scope: Scope = "all"

    @model_validator(mode="after")
    def validate_config(self) -> Self:
        watchlist_id = self.scope.watchlist_id if isinstance(self.scope, WatchlistScope) else None
        validate_rule_config(self.rule_type, self.config, watchlist_id)
        return self


class RulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: WatchlistName | None = None
    config: dict[str, JsonValue] | None = None
    scope: Scope | None = None
    is_active: StrictBool | None = None

    @model_validator(mode="after")
    def require_non_null_changes(self) -> Self:
        if not self.model_fields_set or any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Supply at least one non-null field")
        return self


class RuleResponse(BaseModel):
    id: int
    name: str
    rule_type: str
    config: JsonValue
    scope: Scope
    watchlist_deleted: bool = False
    watchlist_name: str | None = None
    owner_id: int
    is_active: bool
    created_at: UtcTimestamp


class AlertResponse(BaseModel):
    id: int
    rule_id: int
    rule_name: str
    company_id: int
    ticker: str
    company_name: str
    triggered_at: UtcTimestamp
    severity: str
    payload: JsonValue
    is_read: bool
    assigned_to: int | None
    can_assign: bool = False
    acknowledged_by: int | None
    acknowledged_at: UtcTimestamp | None


class InboxFilters(DateRange):
    is_read: bool | None = None
    severity: Severity | None = None
    company_id: Annotated[int, Field(ge=1, le=MAX_SQL_ID)] | None = None
    unresolved: bool | None = None
    page: int = Field(default=1, ge=1, le=21_474_836)
    page_size: int = Field(default=20, ge=1, le=100)


class InboxPage(BaseModel):
    items: list[AlertResponse]
    page: int
    page_size: int
    total: int


class AlertSummary(BaseModel):
    total: int = 0
    unread: int = 0
    unresolved: int = 0
    critical_unresolved: int = 0
    warning_unresolved: int = 0
    info_unresolved: int = 0
    active_rules: int = 0


class AlertAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assigned_to: SqlId | None
