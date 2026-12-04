from datetime import date
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.bankruptcy.altman_us import AltmanUSResult
from app.modules.watchlist.schemas import UtcTimestamp


FEATURES = tuple(f"X{i}" for i in range(1, 19))
NONNEGATIVE_FEATURES = frozenset({"X2", "X3", "X5", "X8", "X10", "X11", "X14", "X17"})


class BankruptcyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    features: dict[str, float] = Field(strict=True)
    input_unit: Literal["dataset_native"] = "dataset_native"
    market: Literal["US"] = "US"
    report_year: int = Field(strict=True)
    display_name: str = Field(default="", max_length=120)
    save_history: bool = True

    @field_validator("report_year")
    @classmethod
    def validate_report_year(cls, value: int) -> int:
        current_year = date.today().year
        if value < 1999 or value > current_year:
            raise ValueError(f"Năm báo cáo phải từ 1999 đến {current_year}.")
        return value

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("features", mode="before")
    @classmethod
    def validate_features(cls, value):
        if not isinstance(value, dict) or set(value) != set(FEATURES):
            raise ValueError("Cần đủ 18 chỉ tiêu X1–X18, không thêm cột khác.")
        if any(type(v) not in (int, float) or abs(v) > 1e18 or not math.isfinite(v) for v in value.values()):
            raise ValueError("Chỉ tiêu phải là số hữu hạn có trị tuyệt đối không quá 10^18.")
        for key in NONNEGATIVE_FEATURES:
            if float(value[key]) < 0:
                raise ValueError(f"Chỉ tiêu {key} không được âm.")
        total_assets = float(value["X10"])
        total_liabilities = float(value["X17"])
        current_assets = float(value["X1"])
        current_liabilities = float(value["X14"])
        inventories = float(value["X5"])
        if total_assets <= 0:
            raise ValueError("Tổng tài sản (X10) phải lớn hơn 0.")
        if current_assets > total_assets:
            raise ValueError("Tài sản ngắn hạn (X1) không được lớn hơn tổng tài sản (X10).")
        if current_liabilities > total_liabilities:
            raise ValueError("Nợ ngắn hạn (X14) không được lớn hơn tổng nợ phải trả (X17).")
        if inventories > current_assets:
            raise ValueError("Hàng tồn kho (X5) không được lớn hơn tài sản ngắn hạn (X1).")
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
    horizon_basis: str = "fiscal_year_dataset_convention"
    calibrated: bool = False
    input_unit: str = "dataset_native"
    research_only: bool = True
    scope_warning: str
    altman_z_1968: AltmanUSResult
    assessment_id: int | None = None
    contributions: list[BankruptcyContribution]
    explanation_space: str
    base_value: float | None
    explanation_status: str
    data_warnings: list[str] = Field(default_factory=list)


class BankruptcyBatchRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row_id: str = Field(min_length=1, max_length=64)
    display_name: str = Field(default="", max_length=120)
    report_year: int = Field(strict=True)
    market: str = Field(default="US", max_length=16)
    input_unit: str = Field(default="dataset_native", max_length=32)
    features: dict[str, object]


class BankruptcyBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: list[BankruptcyBatchRow] = Field(min_length=1, max_length=200)
    save_history: bool = True


class BankruptcyBatchItemResult(BaseModel):
    row_id: str
    display_name: str
    status: Literal["ok", "error"]
    result: BankruptcyResult | None = None
    error: str | None = None


class BankruptcyBatchResponse(BaseModel):
    total: int
    succeeded: int
    failed: int
    items: list[BankruptcyBatchItemResult]


class BankruptcyAssessmentSummary(BaseModel):
    id: int
    user_id: int
    display_name: str
    report_year: int
    target_year: int
    market: str
    input_unit: str
    model_version: str
    artifact_sha256: str
    score: float
    prediction: bool
    threshold_used: float
    altman_z: float | None
    altman_zone: str | None
    calibrated: bool
    created_at: UtcTimestamp


class BankruptcyAssessmentDetail(BankruptcyAssessmentSummary):
    features: dict[str, float]
    contributions: list[BankruptcyContribution]
    altman_z_1968: AltmanUSResult
    base_value: float | None = None
    explanation_space: str | None = None
    data_warnings: list[str] = Field(default_factory=list)


class BankruptcyAssessmentPage(BaseModel):
    items: list[BankruptcyAssessmentSummary]
    total: int
    page: int
    page_size: int


class FeatureInfo(BaseModel):
    key: str
    label: str
    group: int
    nonnegative: bool


class BankruptcyExample(BaseModel):
    name: str
    report_year: int
    features: dict[str, float]


class BankruptcyMetricSet(BaseModel):
    n: int
    positives: int
    prevalence: float
    AP: float
    ROC_AUC: float
    precision: float
    recall: float
    F1: float
    F2: float
    brier: float
    confusion_matrix: list[list[int]]


class BankruptcyUnseenMetrics(BaseModel):
    rows: int
    positives: int
    metrics: BankruptcyMetricSet | None = None


class BankruptcyMetrics(BankruptcyMetricSet):
    baseline: BankruptcyMetricSet | None = None
    validation: BankruptcyMetricSet | None = None
    unseen_companies: BankruptcyUnseenMetrics | None = None
    seen_company_overlap_ratio: float | None = None
    by_target_year: dict[str, BankruptcyMetricSet] = Field(default_factory=dict)
    F2_cluster_bootstrap_CI95: list[float] | None = None


class BankruptcySplitPeriod(BaseModel):
    rows: int
    companies: int
    positives: int
    target_min: int
    target_max: int


class BankruptcySplit(BaseModel):
    train: BankruptcySplitPeriod
    validation: BankruptcySplitPeriod
    test: BankruptcySplitPeriod


class BankruptcyInfo(BaseModel):
    model_version: str
    winner: str
    threshold: float
    calibrated: bool = False
    research_only: bool = True
    input_unit: str
    unit_verified: bool
    unit_label: str
    unit_notice: str
    features: list[FeatureInfo]
    examples: list[BankruptcyExample]
    metrics: BankruptcyMetrics
    split: BankruptcySplit
    limitations: list[str] = Field(default_factory=list)
