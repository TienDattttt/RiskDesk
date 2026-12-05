from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, JsonValue, model_validator

from app.modules.companies.schemas import CompanySummary
from app.modules.watchlist.schemas import UtcTimestamp, WatchlistName


Direction = Literal["asc", "desc"]
Exchange = Literal["HOSE", "HNX"]
Operator = Literal["gt", "gte", "lt", "lte", "eq", "between", "in"]
Transition = Literal["entered_high", "improved_from_high"]
Number = Annotated[FiniteFloat, Field(strict=True)]
MAX_FILTER_VALUES = 1000


class FilterCondition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operator: Operator
    value: Number | Annotated[list[Number], Field(min_length=1, max_length=MAX_FILTER_VALUES)]

    @model_validator(mode="after")
    def validate_operand(self) -> Self:
        if self.operator == "between":
            if not isinstance(self.value, list) or len(self.value) != 2 or self.value[0] > self.value[1]:
                raise ValueError("between requires [minimum, maximum] in ascending order")
        elif self.operator == "in":
            if not isinstance(self.value, list):
                raise ValueError("in requires an array of numbers")
        elif isinstance(self.value, list):
            raise ValueError(f"{self.operator} requires a single number")
        return self


class BaseFilterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: Annotated[int, Field(strict=True, ge=1, le=9999)]
    logic: Literal["AND", "OR"] = "AND"
    conditions: dict[str, FilterCondition]
    exchange: Exchange | None = None
    risk_level: Literal["low", "medium", "high", "unscored"] | None = None
    from_risk_level: Literal["low", "medium", "high"] | None = None
    transition: Transition | None = None

    @model_validator(mode="after")
    def limit_parameters(self) -> Self:
        # Leave room for feature paths and universe parameters under SQL Server's bind limit.
        parameters = sum(
            1 + (len(condition.value) if isinstance(condition.value, list) else 1)
            for condition in self.conditions.values()
        )
        if parameters > MAX_FILTER_VALUES:
            raise ValueError("Too many filter conditions or values")
        return self


class FilterRequest(BaseFilterRequest):
    @model_validator(mode="after")
    def require_criterion(self) -> Self:
        if (
            not self.conditions
            and self.exchange is None
            and self.risk_level is None
            and self.from_risk_level is None
            and self.transition is None
        ):
            raise ValueError("Select an exchange, risk level, or at least one financial condition")
        return self


class ViewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: WatchlistName
    filters: FilterRequest


class ViewPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: WatchlistName | None = None
    filters: FilterRequest | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        if not self.model_fields_set or any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Supply a non-null name or filters")
        return self


class SavedView(BaseModel):
    id: int
    name: str
    filters: JsonValue
    created_at: UtcTimestamp


class ScorePoint(BaseModel):
    year: int
    score: float | None = None


class ScreeningSummary(BaseModel):
    low: int = 0
    medium: int = 0
    high: int = 0
    unscored: int = 0


class ScreeningCompany(CompanySummary):
    fiscal_year: int
    model_version: str
    score: float | None
    features: dict[str, float]
    previous_score: float | None = None
    score_delta: float | None = None
    recent_scores: list[ScorePoint] = Field(default_factory=list)


class RankingPage(BaseModel):
    items: list[ScreeningCompany]
    page: int
    page_size: int
    total: int
    summary: ScreeningSummary | None = None


class ScreeningOptions(BaseModel):
    years: list[int]
    metrics: list[str]
    threshold: float
