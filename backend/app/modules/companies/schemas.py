from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


RiskLevel = Literal["low", "medium", "high"]
SizeGroup = Literal["small", "medium", "large"]
DirectoryRiskFilter = Literal["low", "medium", "high", "unscored"]
DirectorySortBy = Literal["ticker", "score_desc", "score_asc", "delta_desc"]


class CompanySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticker: str
    name: str
    exchange: str


class ScorePoint(BaseModel):
    year: int
    score: float


class CompanyDirectoryItem(CompanySummary):
    latest_year: int | None = None
    latest_score: float | None = None
    previous_score: float | None = None
    score_delta: float | None = None
    risk_level: RiskLevel | None = None
    entity_type: str | None = None
    recent_scores: list[ScorePoint] = Field(default_factory=list)


class CompanyList(BaseModel):
    items: list[CompanyDirectoryItem]
    page: int
    page_size: int
    total: int


class AnnualScore(BaseModel):
    fiscal_year: int
    score: float
    prediction: Literal[0, 1]
    threshold: float
    risk_level: RiskLevel
    model_version: str


class CompanyProfile(CompanySummary):
    fiscal_year: int | None = None
    score: float | None = None
    prediction: Literal[0, 1] | None = None
    threshold: float | None = None
    risk_level: RiskLevel | None = None
    model_version: str | None = None
    percentile: float | None = Field(default=None, description="Score percentile for the same fiscal year and model version.")


class ScoreHistory(BaseModel):
    ticker: str
    items: list[AnnualScore]


class Contribution(BaseModel):
    feature: str
    contribution: float


class ScoreBreakdown(AnnualScore):
    ticker: str
    contributions: list[Contribution]


class FinancialPoint(BaseModel):
    fiscal_year: int
    value: float | None


class FinancialTrend(BaseModel):
    ticker: str
    metric: str
    items: list[FinancialPoint]


class PeerCompany(CompanySummary):
    total_assets: float
    score: float | None = None
    risk_level: RiskLevel | None = None


class PeerMetric(BaseModel):
    value: float
    peer_average: float | None
    industry_average: float | None = Field(description="Average for other companies in the same industry, exchange and year.")
    percentile: float | None
    peer_count: int
    peer_median: float | None = None
    industry_median: float | None = None


class PeerScore(PeerMetric):
    model_version: str


class PeerComparison(BaseModel):
    ticker: str
    exchange: str
    fiscal_year: int
    industry: str | None
    total_assets: float | None
    size_group: SizeGroup | None
    size_percentile: float | None
    peer_count: int
    peers: list[PeerCompany]
    metrics: dict[str, PeerMetric]
    score: PeerScore | None
