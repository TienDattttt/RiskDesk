from datetime import date
from math import isfinite, isnan

from fastapi import HTTPException
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.utils import get_tags

from app.modules.inference.financial_ratios import RATIO_PAIRS, financial_ratios
from app.modules.inference.loader import LoadedModel
from app.modules.inference.schemas import (
    AnnualStatement,
    CompanyRatioScoringRequest,
    CompanyScoringResponse,
    StatementScoringRequest,
    StatementScoringResponse,
)
from app.modules.inference.service import ScoringService


ACCOUNTING_TARGET = "reported EBIT < normalized interest in two consecutive fiscal years"
STATEMENT_FEATURES = frozenset(RATIO_PAIRS) | {f"{name}_lag1" for name in RATIO_PAIRS}
BALANCE_TOLERANCE = 0.01
MIN_RATIO_COUNT = 9


def supports_statements(model: LoadedModel) -> bool:
    return model.target_definition == ACCOUNTING_TARGET and set(model.feature_names) == STATEMENT_FEATURES


def _invalid(*location: str, kind: str, message: str) -> HTTPException:
    return HTTPException(status_code=422, detail=[{
        "location": ["body", *location], "type": kind, "message": message,
    }])


def _validate_forecast_basis(model: LoadedModel, year: int, entity_type: str, *location: str) -> None:
    if not supports_statements(model):
        raise HTTPException(status_code=409, detail="Mô hình hiện tại chưa hỗ trợ dự báo từ số liệu riêng.")
    if year >= date.today().year:
        raise _invalid(*location, "year", kind="future_year",
                       message="Năm báo cáo gần nhất phải là năm tài chính đã kết thúc.")
    if entity_type != "non_financial":
        raise _invalid("entity_type", kind="unsupported_entity_type",
                       message="Mô hình này chỉ áp dụng cho doanh nghiệp phi tài chính.")


def _period_ratios(statement: AnnualStatement, period: str, consolidated: bool) -> dict[str, float]:
    assets = statement.total_assets
    separate_interest = statement.separate_noncontrolling_interest or 0
    if separate_interest and not consolidated:
        raise _invalid(period, "separate_noncontrolling_interest", kind="invalid_scope",
                       message=f"Năm {statement.year}: lợi ích cổ đông không kiểm soát chỉ có trong báo cáo hợp nhất.")
    # Compare in asset units to avoid overflowing the sum of reported amounts.
    financing = statement.liabilities / assets + statement.equity / assets + separate_interest / assets
    if not isfinite(financing) or abs(1 - financing) > BALANCE_TOLERANCE + 1e-12:
        raise _invalid(period, "total_assets", kind="unbalanced_statement",
                       message=f"Năm {statement.year}: tài sản lệch quá 1% so với nợ phải trả và vốn chủ sở hữu.")

    for name, component, total, label in (
        ("current_assets", statement.current_assets, assets, "Tài sản ngắn hạn vượt tổng tài sản."),
        ("current_liabilities", statement.current_liabilities, statement.liabilities, "Nợ ngắn hạn vượt tổng nợ phải trả."),
        ("inventories", statement.inventories, statement.current_assets, "Hàng tồn kho ròng vượt tài sản ngắn hạn."),
        ("cash", statement.cash, statement.current_assets, "Tiền và tương đương tiền vượt tài sản ngắn hạn."),
    ):
        if component is not None and component > total:
            raise _invalid(period, name, kind="invalid_component", message=f"Năm {statement.year}: {label}")
    if statement.current_assets > 0:
        components = ((statement.cash or 0) / statement.current_assets
                      + (statement.inventories or 0) / statement.current_assets)
        if components > 1 + BALANCE_TOLERANCE + 1e-12:
            raise _invalid(period, "current_assets", kind="invalid_current_components",
                           message=f"Năm {statement.year}: tổng tiền và tồn kho ròng vượt tài sản ngắn hạn.")

    amounts = statement.model_dump(exclude={"year", "separate_noncontrolling_interest"}, exclude_none=True)
    ratios = financial_ratios(amounts)
    if len(ratios) < MIN_RATIO_COUNT:
        raise _invalid(period, kind="insufficient_ratios",
                       message=f"Năm {statement.year}: chỉ tính được {len(ratios)}/12 tỷ số. Cần ít nhất 9 tỷ số.")
    return ratios


def _accepts_missing_ratios(model: LoadedModel) -> bool:
    pipeline = model.model
    if not isinstance(pipeline, Pipeline):
        return get_tags(pipeline).input_tags.allow_nan
    for _, step in pipeline.steps:
        if step is None or step == "passthrough":
            continue
        if not get_tags(step).input_tags.allow_nan:
            return False
        if isinstance(step, SimpleImputer) and isinstance(step.missing_values, float) and isnan(step.missing_values):
            return True
    return True


def score_statements(request: StatementScoringRequest, model: LoadedModel) -> StatementScoringResponse:
    current, previous = request.current, request.previous
    _validate_forecast_basis(model, current.year, request.entity_type, "current")
    if previous.year != current.year - 1:
        raise _invalid("previous", "year", kind="nonconsecutive_years",
                       message="Hai năm tài chính phải liền kề, với năm gần nhất ở cột đầu.")

    consolidated = request.report_scope == "consolidated"
    current_ratios = _period_ratios(current, "current", consolidated)
    previous_ratios = _period_ratios(previous, "previous", consolidated)
    observed = {**current_ratios, **{f"{name}_lag1": value for name, value in previous_ratios.items()}}
    if STATEMENT_FEATURES - observed.keys() and not _accepts_missing_ratios(model):
        raise _invalid(kind="missing_ratios", message="Mô hình hiện hành cần đủ 12 tỷ số ở mỗi năm.")
    scoring = ScoringService(model).score_prepared([observed])[0]
    return StatementScoringResponse(
        forecast_year=current.year + 1, current_interest_shortfall=current.ebit < current.interest_expense,
        features={name: observed.get(name) for name in model.feature_names}, scoring=scoring,
    )


def score_company_ratios(request: CompanyRatioScoringRequest, model: LoadedModel) -> CompanyScoringResponse:
    _validate_forecast_basis(model, request.year, request.entity_type)
    ratios = request.features
    for suffix, year in (("", request.year), ("_lag1", request.year - 1)):
        for name, label in (
            ("debt_to_assets", "Tỷ lệ nợ phải trả trên tài sản"),
            ("cash_to_assets", "Tỷ lệ tiền trên tài sản"),
            ("current_ratio", "Hệ số thanh toán hiện hành"),
            ("quick_ratio", "Hệ số thanh toán nhanh"),
            ("interest_to_assets", "Tỷ lệ chi phí lãi vay trên tài sản"),
        ):
            key = name + suffix
            if ratios.get(key, 0) < 0:
                raise _invalid("features", key, kind="negative_ratio", message=f"Năm {year}: {label} phải từ 0 trở lên.")
        cash = "cash_to_assets" + suffix
        if ratios.get(cash, 0) > 1:
            raise _invalid("features", cash, kind="invalid_cash_ratio", message=f"Năm {year}: tỷ lệ tiền trên tài sản tối đa là 100%.")
        quick, current = "quick_ratio" + suffix, "current_ratio" + suffix
        if quick in ratios and current in ratios and ratios[quick] > ratios[current]:
            raise _invalid("features", quick, kind="invalid_quick_ratio",
                           message=f"Năm {year}: hệ số thanh toán nhanh vượt hệ số thanh toán hiện hành.")
        debt_key, equity_key = "debt_to_assets" + suffix, "equity_to_assets" + suffix
        if debt_key in ratios and equity_key in ratios:
            financing = ratios[debt_key] + ratios[equity_key]
            if financing > 1 + BALANCE_TOLERANCE + 1e-12 or financing < 0.85:
                raise _invalid("features", equity_key, kind="unbalanced_ratios",
                               message=f"Năm {year}: tổng tỷ lệ nợ phải trả và vốn chủ sở hữu trên tài sản không cân đối.")
    scoring = ScoringService(model).score_single(ratios)
    return CompanyScoringResponse(
        forecast_year=request.year + 1,
        current_interest_shortfall=ratios["ebit_to_assets"] < ratios["interest_to_assets"],
        scoring=scoring,
    )
