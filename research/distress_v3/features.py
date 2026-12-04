from __future__ import annotations

from collections import defaultdict
from math import isfinite
from pathlib import Path

import numpy as np
import pandas as pd


DEFAULT_PARQUET_DIR = Path("data/raw/a86d37d960c74890d39299d3e400802f832cc789/data")

TOTAL_ASSETS_CODE = "bs_tong_tai_san"
STANDARD_REVENUE_CODE = "is_doanh_so_thuan"
STANDARD_INTEREST_CODE = "is_trong_do_chi_phi_lai_vay"

FINANCIAL_SCHEMA_MARKERS = {
    "is_thu_nhap_lai_va_cac_khoan_thu_nhap_tuong_tu": "bank",
    "is_doanh_thu_phi_bao_hiem": "insurance",
    "is_doanh_thu_thuan_ve_hoat_dong_kinh_doanh": "securities",
}

REPORTED_ITEMS = {
    "balance_sheet": {
        "total_assets": (TOTAL_ASSETS_CODE, "bs_tong_cong_tai_san"),
        "current_assets": ("bs_tai_san_ngan_han",),
        "current_liabilities": ("bs_no_ngan_han",),
        "liabilities": ("bs_no_phai_tra", "bs_tong_no_phai_tra"),
        "inventories": ("bs_hang_ton_kho_rong_746c904f", "bs_hang_ton_kho_rong_fd969671"),
        "equity": ("bs_von_chu_so_huu_4d280b22", "bs_von_chu_so_huu_6cda78ae"),
        "separate_noncontrolling_interest": (
            "bs_loi_ich_cua_co_dong_thieu_so",
            "bs_loi_ich_co_dong_thieu_so_truoc_2015",
            "bs_loi_ich_cua_co_dong_thieu_so_truoc_2015",
        ),
        "cash": ("bs_tien_va_tuong_duong_tien",),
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
    },
    "income_statement": {
        "is_ebit": ("is_ebit",),
        "interest_expense": (STANDARD_INTEREST_CODE,),
        "pretax_income": (
            "is_lai_lo_rong_truoc_thue",
            "is_tong_loi_nhuan_ke_toan_truoc_thue",
            "is_tong_loi_nhuan_truoc_thue",
        ),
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

BASE_RATIO_NAMES = (
    "debt_to_assets",
    "equity_to_assets",
    "current_ratio",
    "quick_ratio",
    "cash_to_assets",
    "revenue_to_assets",
    "net_margin",
    "roa",
    "ebit_vas_to_assets",
    "interest_to_assets",
    "cfo_to_liabilities",
    "cfo_to_assets",
    "interest_ebit_vas_gap_to_assets",
)
LAG_RATIO_NAMES = tuple(f"{name}_lag1" for name in BASE_RATIO_NAMES)
V3_FEATURE_NAMES = (*BASE_RATIO_NAMES, *LAG_RATIO_NAMES)


def normalize_interest_expense(value: float | None) -> float | None:
    if value is None or not isfinite(value):
        return None
    return -float(value) if value <= 0 else float(value)


def compute_ebit_vas(pretax_income: float | None, interest_expense: float | None) -> float | None:
    """Compute Circular 200 VAS EBIT as PBT + normalized interest expense (separate from vendor is_ebit)."""
    norm_interest = normalize_interest_expense(interest_expense)
    if pretax_income is None or norm_interest is None or not isfinite(pretax_income):
        return None
    return float(pretax_income) + norm_interest


def _ratio(numerator: float | None, denominator: float | None, *, require_nonneg_num: bool = False) -> float:
    if numerator is None or denominator is None:
        return np.nan
    if not (isfinite(numerator) and isfinite(denominator)) or denominator <= 0:
        return np.nan
    if require_nonneg_num and numerator < 0:
        return np.nan
    value = float(numerator) / float(denominator)
    return value if isfinite(value) else np.nan


def _altman_z_double_prime(row: dict[str, float | None]) -> float:
    req = ("total_assets", "current_assets", "current_liabilities", "retained_earnings", "ebit_vas", "equity", "liabilities")
    if any(row.get(k) is None or not isfinite(float(row[k])) for k in req):
        return np.nan
    ta = float(row["total_assets"])
    liab = float(row["liabilities"])
    ca = float(row["current_assets"])
    cl = float(row["current_liabilities"])
    if ta <= 0 or liab <= 0 or ca < 0 or cl < 0:
        return np.nan
    total_equity = float(row["equity"]) + float(row.get("separate_noncontrolling_interest") or 0.0)
    z = (
        6.56 * (ca - cl) / ta
        + 3.26 * float(row["retained_earnings"]) / ta
        + 6.72 * float(row["ebit_vas"]) / ta
        + 1.05 * total_equity / liab
    )
    return z if isfinite(z) else np.nan


def build_features_from_statements(raw_df: pd.DataFrame) -> pd.DataFrame:
    """Build 26 VAS-consistent ratios with strict lag masking (zero future leakage)."""
    required_cols = {"ticker", "year", "exchange", "entity_type"}
    if not required_cols.issubset(raw_df.columns):
        raise ValueError(f"Missing required identity columns: {sorted(required_cols - set(raw_df.columns))}")

    df = raw_df.loc[raw_df["entity_type"] == "non_financial"].copy()
    df["year"] = df["year"].astype(int)
    df = df.sort_values(["ticker", "year"]).reset_index(drop=True)
    if df.duplicated(["ticker", "year"]).any():
        raise ValueError("Duplicate (ticker, year) rows detected in statement inputs")

    records: list[dict] = []
    for row in df.to_dict("records"):
        ta = row.get("total_assets")
        ca = row.get("current_assets")
        cl = row.get("current_liabilities")
        liab = row.get("liabilities")
        inv = row.get("inventories")
        eq = row.get("equity")
        nci = row.get("separate_noncontrolling_interest")
        cash = row.get("cash")
        rev = row.get("revenue")
        ni = row.get("net_income")
        cfo = row.get("cfo")
        pbt = row.get("pretax_income")
        raw_int = row.get("interest_expense")
        norm_int = normalize_interest_expense(raw_int)
        ebit_vas = compute_ebit_vas(pbt, raw_int)
        total_eq = (float(eq) + float(nci or 0.0)) if (eq is not None and isfinite(float(eq))) else None

        quick_num = (float(ca) - float(inv)) if (ca is not None and inv is not None and isfinite(float(ca)) and isfinite(float(inv))) else None
        gap_num = (norm_int - ebit_vas) if (norm_int is not None and ebit_vas is not None) else None
        current_bad_vas = pd.NA
        if ebit_vas is not None and norm_int is not None and ta is not None and isfinite(float(ta)) and float(ta) > 0:
            current_bad_vas = int(ebit_vas < norm_int)

        out = {
            "ticker": row["ticker"],
            "year": int(row["year"]),
            "exchange": row["exchange"],
            "entity_type": row["entity_type"],
            "total_assets": ta,
            "is_ebit": row.get("is_ebit"),
            "ebit_vas": ebit_vas,
            "normalized_interest": norm_int,
            "pretax_income": pbt,
            "net_income": ni,
            "current_bad_vas": current_bad_vas,
            "altman_z": _altman_z_double_prime({**row, "ebit_vas": ebit_vas}),
            "debt_to_assets": _ratio(liab, ta, require_nonneg_num=True),
            "equity_to_assets": _ratio(total_eq, ta),
            "current_ratio": _ratio(ca, cl, require_nonneg_num=True),
            "quick_ratio": _ratio(quick_num, cl),
            "cash_to_assets": _ratio(cash, ta, require_nonneg_num=True),
            "revenue_to_assets": _ratio(rev, ta, require_nonneg_num=True),
            "net_margin": _ratio(ni, rev) if (rev is not None and isfinite(float(rev)) and float(rev) > 0) else np.nan,
            "roa": _ratio(ni, ta),
            "ebit_vas_to_assets": _ratio(ebit_vas, ta),
            "interest_to_assets": _ratio(norm_int, ta, require_nonneg_num=True),
            "cfo_to_liabilities": _ratio(cfo, liab) if (liab is not None and isfinite(float(liab)) and float(liab) > 0) else np.nan,
            "cfo_to_assets": _ratio(cfo, ta),
            "interest_ebit_vas_gap_to_assets": _ratio(gap_num, ta),
        }
        records.append(out)

    result = pd.DataFrame(records)
    if result.empty:
        for col in LAG_RATIO_NAMES:
            result[col] = np.nan
        return result

    same_consecutive = (result["ticker"] == result["ticker"].shift(1)) & (result["year"] - result["year"].shift(1) == 1)
    for name in BASE_RATIO_NAMES:
        result[f"{name}_lag1"] = np.where(same_consecutive, result[name].shift(1), np.nan)
    return result


def load_parquet_statements(data_dir: Path = DEFAULT_PARQUET_DIR) -> pd.DataFrame:
    """Load annual HOSE/HNX statements from raw Parquet snapshots."""
    identities: list[pd.DataFrame] = []
    annual_items: dict[tuple[str, int], dict[str, float | None]] = defaultdict(dict)
    for statement, fields in REPORTED_ITEMS.items():
        files = sorted((data_dir / statement).glob("*.parquet"))
        if not files:
            raise ValueError(f"No parquet files for {statement} under {data_dir}")
        codes = {code for aliases in fields.values() for code in aliases}
        if statement == "income_statement":
            codes.update(FINANCIAL_SCHEMA_MARKERS)
        for path in files:
            batch = pd.read_parquet(path, columns=["ticker", "year", "exchange", "item_code", "value"])
            identities.append(batch[["ticker", "year", "exchange"]].drop_duplicates())
            selected = batch.loc[batch["item_code"].isin(codes), ["ticker", "year", "item_code", "value"]]
            for ticker, year, code, value in selected.itertuples(index=False, name=None):
                items = annual_items[ticker, int(year)]
                if pd.isna(value) or not isfinite(float(value)):
                    items.setdefault(code, None)
                    continue
                val = float(value)
                if items.get(code) not in (None, val):
                    raise ValueError(f"Conflicting {code} for {ticker} in {year}")
                items[code] = val

    reports = pd.concat(identities).drop_duplicates()
    reports["year"] = reports["year"].astype(int)
    reports["exchange"] = reports["exchange"].replace({"HSX": "HOSE"})
    rows: list[dict] = []
    for ticker, year, exchange in reports[["ticker", "year", "exchange"]].itertuples(index=False, name=None):
        items = annual_items.get((ticker, year), {})
        schemas = [schema for code, schema in FINANCIAL_SCHEMA_MARKERS.items() if code in items]
        if len(schemas) == 1:
            entity_type = schemas[0]
        elif not schemas and items.get(STANDARD_REVENUE_CODE) is not None and items.get(STANDARD_INTEREST_CODE) is not None:
            entity_type = "non_financial"
        else:
            entity_type = "unknown"
        record: dict[str, object] = {
            "ticker": ticker,
            "year": year,
            "exchange": exchange,
            "entity_type": entity_type,
        }
        for fields in REPORTED_ITEMS.values():
            for field, aliases in fields.items():
                amounts = {value for code in aliases if (value := items.get(code)) is not None}
                if len(amounts) == 1:
                    record[field] = amounts.pop()
                else:
                    record[field] = None
        rows.append(record)
    return pd.DataFrame(rows)
