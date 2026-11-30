from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

FEATURES=tuple(f'X{i}' for i in range(1,19))


class BankruptcyRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    features: dict[str,float]=Field(strict=True)
    input_unit: Literal['dataset_native']
    market: Literal['US','VN','other']='US'
    report_year: int=Field(ge=1999,le=date.today().year,strict=True)
    display_name: str=Field(default='',max_length=120)

    @field_validator('features',mode='before')
    @classmethod
    def validate_features(cls,value):
        import math
        if not isinstance(value,dict) or set(value)!=set(FEATURES):
            raise ValueError('Cần đủ 18 chỉ tiêu X1–X18, không thêm cột khác.')
        if any(type(v) not in (int,float) or abs(v)>1e18 or not math.isfinite(v) for v in value.values()):
            raise ValueError('Chỉ tiêu phải là số hữu hạn có trị tuyệt đối không quá 10^18.')
        return value


class BankruptcyContribution(BaseModel):
    feature: str
    label: str
    value: float
    contribution: float


class BankruptcyResult(BaseModel):
    score: float
    prediction: int
    threshold_used: float
    model_version: str
    artifact_sha256: str
    target_definition: str
    target_year: int
    horizon_basis: str='fiscal_year_dataset_convention'
    calibrated: bool=False
    input_unit: str='dataset_native'
    research_only: bool=True
    scope_warning: str
    contributions: list[BankruptcyContribution]
    explanation_space: str
    base_value: float | None
    explanation_status: str
    data_warnings: list[str]=Field(default_factory=list)


class FeatureInfo(BaseModel):
    key: str
    label: str
    group: int
    nonnegative: bool


class BankruptcyInfo(BaseModel):
    model_version: str
    winner: str
    threshold: float
    calibrated: bool=False
    research_only: bool=True
    input_unit: str
    unit_verified: bool
    unit_label: str
    unit_notice: str
    features: list[FeatureInfo]
    examples: list[dict]
    metrics: dict
    split: dict
