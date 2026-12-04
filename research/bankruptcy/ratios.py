from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin


RAW_FEATURES = tuple(f"X{i}" for i in range(1, 19))
# Excludes X4 (EBITDA), X13 (gross profit), X16 (total sales), X18 (operating expenses).
RATIO_NAMES = (
    # 5 Altman Z (1968) components
    "wc_to_ta",
    "re_to_ta",
    "ebit_to_ta",
    "mv_to_tl",
    "sales_to_ta",
    # 13 scale-invariant liquidity, leverage, profitability, and efficiency ratios
    "current_ratio",
    "quick_ratio",
    "inventory_to_ca",
    "inventory_to_ta",
    "receivables_to_ta",
    "debt_to_assets",
    "lt_debt_to_assets",
    "st_debt_share",
    "cogs_to_sales",
    "dep_to_ta",
    "net_margin",
    "roa",
    "ebit_margin",
)


def _safe_div(numerator: np.ndarray, denominator: np.ndarray) -> np.ndarray:
    num = np.asarray(numerator, dtype=np.float64)
    den = np.asarray(denominator, dtype=np.float64)
    out = np.full(num.shape, np.nan, dtype=np.float64)
    valid = np.isfinite(num) & np.isfinite(den) & (np.abs(den) > 0.0)
    np.divide(num, den, out=out, where=valid)
    return out


def compute_us_bankruptcy_ratios(X: pd.DataFrame | np.ndarray) -> np.ndarray:
    """Transform raw dollar-level X1..X18 inputs into 18 strictly scale-invariant ratios."""
    if isinstance(X, pd.DataFrame):
        cols = {col: X[col].to_numpy(dtype=np.float64) for col in RAW_FEATURES}
    else:
        arr = np.asarray(X, dtype=np.float64)
        if arr.ndim != 2 or arr.shape[1] != len(RAW_FEATURES):
            raise ValueError(f"Expected shape (n, {len(RAW_FEATURES)}), got {arr.shape}")
        cols = {f"X{i + 1}": arr[:, i] for i in range(len(RAW_FEATURES))}

    x1, x2, x3 = cols["X1"], cols["X2"], cols["X3"]
    x5, x6, x7, x8 = cols["X5"], cols["X6"], cols["X7"], cols["X8"]
    x9, x10, x11, x12 = cols["X9"], cols["X10"], cols["X11"], cols["X12"]
    x14, x15, x17 = cols["X14"], cols["X15"], cols["X17"]

    ratios = np.column_stack([
        _safe_div(x1 - x14, x10),
        _safe_div(x15, x10),
        _safe_div(x12, x10),
        _safe_div(x8, x17),
        _safe_div(x9, x10),
        _safe_div(x1, x14),
        _safe_div(x1 - x5, x14),
        _safe_div(x5, x1),
        _safe_div(x5, x10),
        _safe_div(x7, x10),
        _safe_div(x17, x10),
        _safe_div(x11, x10),
        _safe_div(x14, x17),
        _safe_div(x2, x9),
        _safe_div(x3, x10),
        _safe_div(x6, x9),
        _safe_div(x6, x10),
        _safe_div(x12, x9),
    ])
    ratios[~np.isfinite(ratios)] = np.nan
    return ratios


def altman_z_1968_scores(frame: pd.DataFrame) -> np.ndarray:
    """Compute Altman Z (1968) values directly from raw US financial columns."""
    r = compute_us_bankruptcy_ratios(frame)
    return 1.2 * r[:, 0] + 1.4 * r[:, 1] + 3.3 * r[:, 2] + 0.6 * r[:, 3] + 1.0 * r[:, 4]


class USBankruptcyRatioTransformer(BaseEstimator, TransformerMixin):
    """Sklearn transformer converting nominal US GAAP dollar inputs into scale-invariant financial ratios."""

    def fit(self, X, y=None):
        self.feature_names_in_ = np.asarray(RAW_FEATURES, dtype=object)
        self.n_features_in_ = len(RAW_FEATURES)
        return self

    def transform(self, X):
        return compute_us_bankruptcy_ratios(X)

    def get_feature_names_out(self, input_features=None):
        return np.asarray(RATIO_NAMES, dtype=object)
