from typing import Literal

from pydantic import BaseModel, Field

from app.modules.companies.schemas import CompanySummary, RiskLevel


GroupBy = Literal["exchange", "size_bucket"]
Direction = Literal["worse", "better"]


class RiskCount(BaseModel):
    count: int
    percent: float


class RiskDelta(BaseModel):
    count: int
    percentage_points: float


class Snapshot(BaseModel):
    year: int | None
    total_companies: int
    risk_levels: dict[str, RiskCount]


class SummaryDelta(BaseModel):
    total_companies: int
    risk_levels: dict[str, RiskDelta]


class Summary(Snapshot):
    previous_year: Snapshot | None
    delta: SummaryDelta | None


class RiskGroup(BaseModel):
    group: str | None = Field(description="Null groups contain companies with missing group data.")
    total_companies: int
    risk_levels: dict[str, RiskCount]


class Distribution(BaseModel):
    year: int | None
    group_by: GroupBy
    groups: list[RiskGroup]


class Heatmap(BaseModel):
    year: int | None
    group_by: Literal["industry", "size_bucket"]
    fallback_reason: Literal["no_industry_data"] | None
    groups: list[RiskGroup]


class Mover(CompanySummary):
    score: float
    previous_score: float
    delta: float
    model_version: str
    previous_model_version: str
    risk_level: RiskLevel
    previous_risk_level: RiskLevel | None = None


class Movers(BaseModel):
    year: int | None
    previous_year: int | None
    direction: Direction
    items: list[Mover]


class TransitionCell(BaseModel):
    from_level: RiskLevel
    to_level: RiskLevel
    count: int
    percent: float


class Transitions(BaseModel):
    year: int | None
    previous_year: int | None
    same_basis: bool
    total: int
    upgraded_to_high: int
    improved_from_high: int
    unchanged: int
    cells: list[TransitionCell]


class TrendPoint(BaseModel):
    year: int
    low_risk_count: int = 0
    medium_risk_count: int = 0
    high_risk_count: int
    total_companies: int = Field(description="Zero indicates a year without scores.")


class Trend(BaseModel):
    items: list[TrendPoint]
