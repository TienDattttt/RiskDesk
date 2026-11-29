from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator


FiniteFeature = Annotated[float, Field(strict=True, allow_inf_nan=False)]


class ScoringRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    features: dict[str, FiniteFeature] = Field(
        description="Financial ratios keyed by the exact feature names returned by model-info."
    )

    @field_validator("features")
    @classmethod
    def validate_feature_names(cls, features: dict[str, float], info: ValidationInfo) -> dict[str, float]:
        if info.context is None:
            return features
        expected = set(info.context["feature_names"])
        missing = sorted(expected - features.keys())
        unexpected = sorted(features.keys() - expected)
        errors = []
        if missing:
            errors.append(f"Missing features: {', '.join(missing)}")
        if unexpected:
            errors.append(f"Unexpected features: {', '.join(unexpected)}")
        if errors:
            raise ValueError(". ".join(errors))
        return features


class FeatureContribution(BaseModel):
    feature: str
    contribution: float = Field(description="Contribution to the class 1 score in log-odds units.")


class ScoringResponse(BaseModel):
    score: float = Field(ge=0, le=1, description="Model probability for class 1.")
    prediction: Literal[0, 1]
    threshold_used: float = Field(ge=0, le=1)
    model_version: str
    feature_contributions: list[FeatureContribution] | None = None


class CompanyModelInfoResponse(BaseModel):
    model_version: str
    feature_names: tuple[str, ...]
    statement_input_supported: bool


class ModelInfoResponse(CompanyModelInfoResponse):
    threshold: float = Field(ge=0, le=1)
    loaded_at: datetime
    trained_at: datetime | None
    metrics: JsonValue


NonnegativeAmount = Annotated[FiniteFeature, Field(ge=0)]


class AnnualStatement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: Annotated[int, Field(strict=True, ge=2000)]
    total_assets: Annotated[FiniteFeature, Field(gt=0)]
    liabilities: NonnegativeAmount
    equity: FiniteFeature
    separate_noncontrolling_interest: FiniteFeature | None = None
    current_assets: NonnegativeAmount
    current_liabilities: NonnegativeAmount
    inventories: NonnegativeAmount | None = None
    cash: NonnegativeAmount | None = None
    revenue: FiniteFeature
    net_income: FiniteFeature | None = None
    ebit: FiniteFeature
    interest_expense: NonnegativeAmount
    cfo: FiniteFeature | None = None


class StatementScoringRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current: AnnualStatement
    previous: AnnualStatement
    entity_type: Literal["non_financial", "financial"]
    report_scope: Literal["consolidated", "standalone"]


class CompanyRatioScoringRequest(ScoringRequest):
    year: Annotated[int, Field(strict=True, ge=2001)]
    entity_type: Literal["non_financial", "financial"]


class CompanyScoringResponse(BaseModel):
    forecast_year: int
    current_interest_shortfall: bool
    scoring: ScoringResponse


class StatementScoringResponse(CompanyScoringResponse):
    features: dict[str, float | None]


class ScoringValidationIssue(BaseModel):
    location: list[str | int]
    type: str
    message: str | None = None


class ScoringValidationResponse(BaseModel):
    detail: list[ScoringValidationIssue]
    request_id: str
