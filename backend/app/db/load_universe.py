"""Load company-year features and retrospective scores from a local financial snapshot."""

import argparse
import json
import logging
from collections import defaultdict
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import Engine, insert, select
from sqlalchemy.orm import Session
from threadpoolctl import threadpool_limits

from app.core.config import get_settings
from app.db.company_names import load_company_names
from app.db.session import acquire_transaction_lock, create_database_engine
from app.modules.companies.models import Company, FinancialFeature
from app.modules.inference.financial_ratios import financial_ratios
from app.modules.inference.loader import LoadedModel, load_bootstrap_model
from app.modules.portfolio.service import CACHE_GENERATION_KEY
from app.modules.scores.models import Score

logger = logging.getLogger(__name__)


KEY = ["ticker", "year"]
IDENTITY = [*KEY, "exchange"]
TOTAL_ASSETS_CODE = "bs_tong_tai_san"
REPORTED_FINANCIALS = "reported_financials"
REPORTED_RATIOS = "reported_ratios"
STANDARD_REVENUE_CODE = "is_doanh_so_thuan"
STANDARD_INTEREST_CODE = "is_trong_do_chi_phi_lai_vay"

# The item dictionary gives these amounts in VND. Each alias names a reported
# statement total in one of the publisher's schemas.
REPORTED_ITEMS = {
    "balance_sheet": {
        "total_assets": (TOTAL_ASSETS_CODE, "bs_tong_cong_tai_san"),
        "current_assets": ("bs_tai_san_ngan_han",),
        "current_liabilities": ("bs_no_ngan_han",),
        "long_term_liabilities": ("bs_no_dai_han",),
        "liabilities": ("bs_no_phai_tra", "bs_tong_no_phai_tra"),
        "inventories": ("bs_hang_ton_kho_rong_746c904f", "bs_hang_ton_kho_rong_fd969671"),
        "fixed_assets": ("bs_tai_san_co_dinh",),
        "equity": ("bs_von_chu_so_huu_4d280b22", "bs_von_chu_so_huu_6cda78ae"),
        "separate_noncontrolling_interest": (
            "bs_loi_ich_cua_co_dong_thieu_so",
            "bs_loi_ich_co_dong_thieu_so_truoc_2015",
            "bs_loi_ich_cua_co_dong_thieu_so_truoc_2015",
        ),
        "cash": ("bs_tien_va_tuong_duong_tien",),
        # All three are period-end totals. The prior-year and current-year
        # undistributed profit detail lines are excluded.
        "retained_earnings": (
            "bs_lai_chua_phan_phoi",
            "bs_loi_nhuan_chua_phan_phoi",
            "bs_loi_nhuan_sau_thue_chua_phan_phoi",
        ),
    },
    "cash_flow": {
        "cfo": (
            "cf_luu_chuyen_tien_thuan_tu_cac_hoat_dong_san_xuat_kinh_doanh",
            "cf_luu_chuyen_thuan_tu_hoat_dong_kinh_doanh_chung_khoan",
            "cf_luu_chuyen_tien_thuan_tu_hoat_dong_kinh_doanh",
        ),
        "cfi": (
            "cf_luu_chuyen_tien_te_rong_tu_hoat_dong_dau_tu",
            "cf_luu_chuyen_tu_hoat_dong_dau_tu",
            "cf_luu_chuyen_tien_thuan_tu_hoat_dong_dau_tu",
        ),
        "cff": (
            "cf_luu_chuyen_tien_te_tu_hoat_dong_tai_chinh",
            "cf_luu_chuyen_thuan_tu_hoat_dong_tai_chinh",
            "cf_luu_chuyen_tien_tu_hoat_dong_tai_chinh",
            "cf_luu_chuyen_tien_thuan_tu_hoat_dong_tai_chinh",
        ),
        "capital_expenditure": (
            "cf_tien_chi_de_mua_sam_xay_dung_tscd_va_cac_tai_san_dai_han_khac",
            "cf_tien_chi_mua_sam_xay_dung_tscd_va_cac_tai_san_dai_han_khac",
        ),
        "net_cash_flow": ("cf_luu_chuyen_tien_thuan_trong_ky",),
        "starting_cash": ("cf_tien_va_tuong_duong_tien_dau_ky",),
        "ending_cash": ("cf_tien_va_tuong_duong_tien_cuoi_ky",),
    },
    "income_statement": {
        "ebit": ("is_ebit",),
        "cost_of_sales": ("is_gia_von_hang_ban",),
        "gross_profit": ("is_lai_gop", "is_loi_nhuan_gop"),
        "selling_expenses": ("is_chi_phi_ban_hang",),
        "admin_expenses": ("is_chi_phi_quan_ly_doanh_nghiep",),
        "interest_expense": (STANDARD_INTEREST_CODE,),
        "pretax_income": ("is_lai_lo_rong_truoc_thue", "is_tong_loi_nhuan_ke_toan_truoc_thue", "is_tong_loi_nhuan_truoc_thue"),
        "revenue": (
            STANDARD_REVENUE_CODE,
            "is_doanh_thu_thuan_ve_hoat_dong_kinh_doanh",
            "is_doanh_thu_thuan_tu_hoat_dong_kinh_doanh_bao_hiem",
        ),
        "net_income": (
            "is_lai_lo_thuan_sau_thue",
            "is_loi_nhuan_ke_toan_sau_thue",
            "is_loi_nhuan_sau_thue",
            "is_loi_nhuan_sau_thue_thu_nhap_doanh_nghiep",
        ),
    },
}

# Keep the financial schema markers and standard income signal aligned with
# ml_release/source_contract.json and prepare_features in e2e_fin_distress.ipynb.
FINANCIAL_SCHEMA_MARKERS = {
    "is_thu_nhap_lai_va_cac_khoan_thu_nhap_tuong_tu": "bank",
    "is_doanh_thu_phi_bao_hiem": "insurance",
    "is_doanh_thu_thuan_ve_hoat_dong_kinh_doanh": "securities",
}
ReportedFinancials = dict[str, float | str]
FeatureData = dict[str, float | ReportedFinancials]


@dataclass
class Universe:
    companies: dict[str, str]
    features: dict[tuple[str, int], FeatureData]
    scores: dict[tuple[str, int], float]


def _reported_financials(exchange: str, items: dict[str, float | None]) -> ReportedFinancials:
    schemas = [schema for code, schema in FINANCIAL_SCHEMA_MARKERS.items() if code in items]
    entity_type = "unknown"
    if len(schemas) == 1:
        entity_type = schemas[0]
    elif not schemas and items.get(STANDARD_REVENUE_CODE) is not None and items.get(STANDARD_INTEREST_CODE) is not None:
        entity_type = "non_financial"

    reported: ReportedFinancials = {"exchange": exchange, "entity_type": entity_type}
    for fields in REPORTED_ITEMS.values():
        for field, aliases in fields.items():
            amounts = {value for code in aliases if (value := items.get(code)) is not None}
            # A total is usable when the lines available for it agree.
            if len(amounts) == 1:
                reported[field] = amounts.pop()
    return reported


def _reported_ratios(reported: ReportedFinancials) -> dict[str, float]:
    amounts = {key: value for key, value in reported.items() if isinstance(value, float)}
    interest = amounts.pop("interest_expense", None)
    if interest is not None and interest <= 0:
        amounts["interest_expense"] = -interest
    return financial_ratios(amounts)


def read_universe(data_dir: Path, scoring_csv: Path, model: LoadedModel) -> Universe:
    identities = []
    annual_items: dict[tuple[str, int], dict[str, float | None]] = defaultdict(dict)
    for statement, fields in REPORTED_ITEMS.items():
        files = sorted((data_dir / statement).glob("*.parquet"))
        if not files:
            raise ValueError(f"No parquet files for {statement} under {data_dir}")
        codes = {code for aliases in fields.values() for code in aliases}
        if statement == "income_statement":
            codes.update(FINANCIAL_SCHEMA_MARKERS)
        for path in files:
            batch = pd.read_parquet(path, columns=[*IDENTITY, "item_code", "value"])
            identities.append(batch[IDENTITY].drop_duplicates())
            selected = batch.loc[batch["item_code"].isin(codes), [*KEY, "item_code", "value"]]
            for ticker, year, code, value in selected.itertuples(index=False, name=None):
                items = annual_items[ticker, year]
                if pd.isna(value) or not np.isfinite(value):
                    items.setdefault(code, None)
                    continue
                if items.get(code) not in (None, value):
                    raise ValueError(f"Conflicting {code} for {ticker} in {year}")
                items[code] = float(value)

    reports = pd.concat(identities).drop_duplicates()
    if reports.duplicated(KEY).any():
        raise ValueError("The source contains multiple exchanges for the same company-year")
    reports["exchange"] = reports["exchange"].replace({"HSX": "HOSE"})
    companies = reports.sort_values("year").drop_duplicates("ticker", keep="last")
    features: dict[tuple[str, int], FeatureData] = {}
    for ticker, year, exchange in reports[IDENTITY].itertuples(index=False, name=None):
        items = annual_items.get((ticker, year), {})
        reported = _reported_financials(exchange, items)
        row: FeatureData = {REPORTED_FINANCIALS: reported}
        if reported["entity_type"] == "non_financial" and (ratios := _reported_ratios(reported)):
            # Public financial ratios are separate from the model's eligibility-checked inputs.
            row[REPORTED_RATIOS] = ratios
        assets_value = items.get(TOTAL_ASSETS_CODE)
        if assets_value is None:
            assets_value = reported.get("total_assets")
        if isinstance(assets_value, float):
            row["total_assets"] = assets_value
        features[ticker, year] = row

    columns = list(model.feature_names)
    inputs = pd.read_csv(scoring_csv, usecols=[*KEY, *columns], dtype={"ticker": str})
    if inputs.empty or inputs.duplicated(KEY).any():
        raise ValueError("Scoring CSV must contain exactly one input row per company-year it covers")
    matrix = inputs[columns].replace([np.inf, -np.inf], np.nan)
    with threadpool_limits(limits=1):
        probabilities = model.model.predict_proba(matrix if model.use_named_columns else matrix.to_numpy())
    scores = {}
    for key, values, probability in zip(
        inputs[KEY].itertuples(index=False, name=None),
        matrix.itertuples(index=False, name=None),
        probabilities[:, model.positive_class_index],
        strict=True,
    ):
        if key not in features:
            raise ValueError(f"No financial source row for {key}")
        if not 0 <= probability <= 1:
            raise ValueError(f"Invalid model score for {key}")
        features[key].update({column: float(value) for column, value in zip(columns, values) if pd.notna(value)})
        scores[key] = float(probability)
    return Universe(dict(zip(companies["ticker"], companies["exchange"])), features, scores)


def _current_interest_shortfall(payload: dict) -> bool | None:
    reported = payload.get(REPORTED_FINANCIALS)
    if not isinstance(reported, dict):
        return None
    ebit = reported.get("ebit")
    interest = reported.get("interest_expense")
    if type(ebit) not in (int, float) or type(interest) not in (int, float):
        return None
    if not (isfinite(ebit) and isfinite(interest)):
        return None
    normalized_interest = -float(interest) if interest <= 0 else float(interest)
    return float(ebit) < normalized_interest


def store_universe(
    engine: Engine, universe: Universe, model: LoadedModel, *, redis_url: str | None = None,
) -> dict[str, int]:
    company_names = load_company_names()
    with Session(engine) as session, session.begin():
        if not acquire_transaction_lock(session, "load_financial_universe"):
            raise RuntimeError("Could not acquire the financial universe import lock")

        company_ids = dict(session.execute(select(Company.ticker, Company.id)).tuples().all())
        companies = [
            {"ticker": ticker, "name": company_names.get(ticker, ticker), "exchange": exchange}
            for ticker, exchange in universe.companies.items() if ticker not in company_ids
        ]
        if companies:
            session.execute(insert(Company), companies)
            company_ids = dict(session.execute(select(Company.ticker, Company.id)).tuples().all())

        existing_features = {
            (row.company_id, row.fiscal_year): row for row in session.scalars(select(FinancialFeature))
        }
        features = []
        enriched = 0
        for (ticker, year), values in universe.features.items():
            company_id = company_ids[ticker]
            if (row := existing_features.get((company_id, year))) is None:
                features.append({"company_id": company_id, "fiscal_year": year, "feature_data": json.dumps(values)})
            elif values and isinstance(payload := json.loads(row.feature_data), dict):
                updates = {key: value for key, value in values.items() if payload.get(key) is None}
                if REPORTED_FINANCIALS in values and payload.get(REPORTED_FINANCIALS) != values[REPORTED_FINANCIALS]:
                    updates[REPORTED_FINANCIALS] = values[REPORTED_FINANCIALS]
                if payload.get(REPORTED_RATIOS, {}) != values.get(REPORTED_RATIOS, {}):
                    updates[REPORTED_RATIOS] = values.get(REPORTED_RATIOS, {})
                if updates:
                    row.feature_data = json.dumps(payload | updates, ensure_ascii=False)
                    enriched += 1
        if features:
            session.execute(insert(FinancialFeature), features)

        existing_scores = set(session.execute(
            select(Score.company_id, Score.fiscal_year).where(Score.model_version == model.model_version)
        ).tuples())
        scores = [
            {
                "company_id": company_ids[ticker], "fiscal_year": year, "score": score,
                "threshold": model.threshold, "prediction": score >= model.threshold,
                "model_version": model.model_version, "run_purpose": "production",
                "current_interest_shortfall": _current_interest_shortfall(universe.features.get((ticker, year), {})),
            }
            for (ticker, year), score in universe.scores.items() if (company_ids[ticker], year) not in existing_scores
        ]
        if scores:
            session.execute(insert(Score), scores)
        counts = {
            "companies": len(companies), "financial_features": len(features),
            "enriched_features": enriched, "scores": len(scores),
        }

    if redis_url and any(counts.values()):
        try:
            with Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2) as redis:
                redis.set(CACHE_GENERATION_KEY, uuid4().hex)
        except RedisError:
            logger.warning("universe_cache_invalidation_failed", exc_info=True)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--financial-data", type=Path, required=True, help="Directory containing the three statement folders")
    parser.add_argument("--scoring-csv", type=Path, required=True, help="Company-year dataset with every model input column")
    args = parser.parse_args()
    settings = get_settings()
    model = load_bootstrap_model(settings.model_path)
    universe = read_universe(args.financial_data, args.scoring_csv, model)
    engine = create_database_engine(settings.database_url, pooled=False)
    try:
        inserted = store_universe(engine, universe, model, redis_url=settings.redis_url)
    finally:
        engine.dispose()
    print(json.dumps({"model_version": model.model_version, "inserted_or_enriched": inserted}))


if __name__ == "__main__":
    main()
