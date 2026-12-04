from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from app.modules.companies.schemas import CompanySummary

EntityType = Literal["non_financial", "bank", "insurance", "securities", "unknown"]
AltmanZone = Literal["distress", "grey", "safe"]
AltmanStatus = Literal[
    "scored", "missing_statements", "unknown_entity", "excluded_financial", "missing_inputs", "invalid_inputs",
]
AltmanComponentKey = Literal["working_capital", "retained_earnings", "ebit", "book_equity"]
RiskLevel = Literal["low", "medium", "high"]
RegulatoryStatus = Literal["evaluated", "excluded_financial", "insufficient_data"]


class AnalyticsOutput(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class ReportedFinancials(AnalyticsOutput):
    entity_type: EntityType = "unknown"
    exchange: str | None = None
    total_assets: FiniteFloat | None = None
    current_assets: FiniteFloat | None = None
    current_liabilities: FiniteFloat | None = None
    long_term_liabilities: FiniteFloat | None = None
    liabilities: FiniteFloat | None = None
    inventories: FiniteFloat | None = None
    fixed_assets: FiniteFloat | None = None
    equity: FiniteFloat | None = None
    separate_noncontrolling_interest: FiniteFloat | None = None
    retained_earnings: FiniteFloat | None = None
    ebit: FiniteFloat | None = None
    revenue: FiniteFloat | None = None
    cost_of_sales: FiniteFloat | None = None
    gross_profit: FiniteFloat | None = None
    selling_expenses: FiniteFloat | None = None
    admin_expenses: FiniteFloat | None = None
    interest_expense: FiniteFloat | None = None
    pretax_income: FiniteFloat | None = None
    net_income: FiniteFloat | None = None
    cfo: FiniteFloat | None = None
    cfi: FiniteFloat | None = None
    cff: FiniteFloat | None = None
    cash: FiniteFloat | None = None
    capital_expenditure: FiniteFloat | None = None
    net_cash_flow: FiniteFloat | None = None
    starting_cash: FiniteFloat | None = None
    ending_cash: FiniteFloat | None = None


class AltmanComponent(BaseModel):
    key: AltmanComponentKey
    ratio: FiniteFloat
    weight: FiniteFloat
    contribution: FiniteFloat


class AltmanResult(AnalyticsOutput):
    status: AltmanStatus
    value: FiniteFloat | None = None
    zone: AltmanZone | None = None
    fields: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    components: list[AltmanComponent] = Field(default_factory=list)


class RegulatoryFlags(AnalyticsOutput):
    status: RegulatoryStatus = "evaluated"
    evaluated_year: int | None = None
    negative_equity: bool = False
    accumulated_loss: bool = False
    consecutive_losses_2y: bool = False
    consecutive_losses_3y: bool = False
    decree_155_delisting_risk: bool = False
    notes: list[str] = Field(default_factory=list)


class AltmanMethod(AnalyticsOutput):
    variant: Literal["Z''"] = "Z''"
    distress_below: float = 1.1
    safe_above: float = 2.6


class DataProvenance(AnalyticsOutput):
    dataset: str = "thanhnp-uel/vietnam-listed-companies-financial-statements"
    revision: str = "a86d37d960c74890d39299d3e400802f832cc789"
    unit: Literal["VND"] = "VND"
    frequency: Literal["annual"] = "annual"


class AnalyticsYear(BaseModel):
    year: int
    companies: int
    reported: int
    scored: int
    low: int
    medium: int
    high: int
    altman_scored: int
    altman_distress: int
    altman_grey: int
    altman_safe: int


class ExchangeYear(BaseModel):
    year: int
    exchange: str
    scored: int
    high: int


class HistogramBin(BaseModel):
    lower: float
    upper: float
    count: int


class AnalyticsCompanyPoint(CompanySummary):
    ml_score: float | None
    risk_level: RiskLevel | None
    model_version: str | None
    altman_z: float | None
    altman_zone: AltmanZone | None
    entity_type: str | None = None
    altman_status: str | None = None


class MarketAnalytics(AnalyticsOutput):
    year: int | None
    available_years: list[int]
    timeline: list[AnalyticsYear]
    exchange_history: list[ExchangeYear]
    histogram: list[HistogramBin]
    companies: list[AnalyticsCompanyPoint]
    ml_threshold: float | None = None
    model_version: str | None = None
    altman: AltmanMethod = Field(default_factory=AltmanMethod)
    source: DataProvenance = Field(default_factory=DataProvenance)


class CompanyFinancialYear(BaseModel):
    year: int
    financials: ReportedFinancials | None
    ml_score: float | None
    risk_level: RiskLevel | None
    model_version: str | None
    threshold: float | None = None
    current_interest_shortfall: bool | None = None
    altman: AltmanResult
    regulatory_flags: RegulatoryFlags | None = None


class CompanyAnalytics(AnalyticsOutput):
    company: CompanySummary
    years: list[CompanyFinancialYear]
    altman: AltmanMethod = Field(default_factory=AltmanMethod)
    source: DataProvenance = Field(default_factory=DataProvenance)
    regulatory: RegulatoryFlags = Field(default_factory=RegulatoryFlags)
