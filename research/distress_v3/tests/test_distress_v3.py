import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from research.distress_v3.features import (
    DEFAULT_PARQUET_DIR,
    V3_FEATURE_NAMES,
    build_features_from_statements,
    compute_ebit_vas,
    load_parquet_statements,
)
from research.distress_v3.labels import add_v3_labels, split_distress_v3
from research.distress_v3.train import fit_platt_calibrator, train_distress_v3


REPO_ROOT = Path(__file__).resolve().parents[3]


def test_real_parquet_ebit_vas_separates_from_is_ebit_for_vic_and_msn():
    raw = load_parquet_statements(REPO_ROOT / DEFAULT_PARQUET_DIR)
    feats = build_features_from_statements(raw)
    assert [col for col in V3_FEATURE_NAMES] and all(col in feats.columns for col in V3_FEATURE_NAMES)
    assert len(V3_FEATURE_NAMES) == 26

    for ticker in ("VIC", "MSN"):
        sub = feats.loc[feats["ticker"] == ticker].sort_values("year")
        assert not sub.empty
        row = sub.iloc[-1]
        expected_ebit = compute_ebit_vas(float(row["pretax_income"]), -float(row["normalized_interest"]))
        assert np.isclose(float(row["ebit_vas"]), float(expected_ebit), rtol=1e-12)
        if ticker == "VIC" and int(row["year"]) == 2025:
            assert int(row["current_bad_vas"]) == 0
            assert float(row["ebit_vas"]) != float(row["is_ebit"])


def test_no_future_leakage_and_strict_lag_masking():
    base_rows = []
    for year in (2018, 2019, 2021, 2022):
        base_rows.append({
            "ticker": "AAA", "year": year, "exchange": "HOSE", "entity_type": "non_financial",
            "total_assets": 1000.0 + year, "current_assets": 500.0, "current_liabilities": 250.0,
            "liabilities": 500.0, "inventories": 100.0, "equity": 500.0,
            "separate_noncontrolling_interest": 0.0, "cash": 100.0, "retained_earnings": 120.0,
            "revenue": 800.0 + year, "net_income": 60.0, "cfo": 70.0,
            "pretax_income": 80.0, "interest_expense": -20.0, "is_ebit": 50.0,
        })
    df_orig = build_features_from_statements(pd.DataFrame(base_rows))
    mutated_rows = [dict(r) for r in base_rows]
    mutated_rows[-1]["total_assets"] = 999999.0
    mutated_rows[-1]["pretax_income"] = -5000.0
    df_mut = build_features_from_statements(pd.DataFrame(mutated_rows))

    # Perturbing year 2022 does not alter any feature for year <= 2021
    pd.testing.assert_frame_equal(
        df_orig.loc[df_orig["year"] <= 2021, list(V3_FEATURE_NAMES)].reset_index(drop=True),
        df_mut.loc[df_mut["year"] <= 2021, list(V3_FEATURE_NAMES)].reset_index(drop=True),
    )
    # Gap between 2019 and 2021 masks lag1 on 2021 to NaN, whereas 2019 has lag1 from 2018
    row_2019 = df_orig.loc[df_orig["year"] == 2019].iloc[0]
    row_2021 = df_orig.loc[df_orig["year"] == 2021].iloc[0]
    assert pd.notna(row_2019["debt_to_assets_lag1"])
    assert pd.isna(row_2021["debt_to_assets_lag1"])


def test_onset_and_continuation_labels_and_temporal_embargo_splits():
    rows = []
    for ticker, pattern in (("GOOD", [0, 0, 1, 0]), ("BAD", [1, 1, 0, 1])):
        for idx, bad in enumerate(pattern):
            year = 2018 + idx
            rows.append({
                "ticker": ticker, "year": year, "exchange": "HOSE", "entity_type": "non_financial",
                "total_assets": 1000.0, "current_assets": 500.0, "current_liabilities": 250.0,
                "liabilities": 400.0, "inventories": 50.0, "equity": 600.0,
                "separate_noncontrolling_interest": 0.0, "cash": 100.0, "retained_earnings": 100.0,
                "revenue": 700.0, "net_income": 20.0, "cfo": 30.0,
                "pretax_income": -10.0 if bad else 40.0,
                "interest_expense": -20.0,
                "is_ebit": 10.0,
            })
    labeled = add_v3_labels(build_features_from_statements(pd.DataFrame(rows)))
    good_2019 = labeled[(labeled["ticker"] == "GOOD") & (labeled["year"] == 2019)].iloc[0]
    assert good_2019["y_onset"] == 1 and pd.isna(good_2019["y_continuation"])
    bad_2018 = labeled[(labeled["ticker"] == "BAD") & (labeled["year"] == 2018)].iloc[0]
    assert bad_2018["y_continuation"] == 1 and pd.isna(bad_2018["y_onset"])


def test_calibrator_uses_validation_only_and_end_to_end_manifest():
    val_scores = np.array([0.1, 0.2, 0.8, 0.9, 0.15, 0.85])
    val_y = np.array([0, 0, 1, 1, 0, 1])
    cal = fit_platt_calibrator(val_scores, val_y)
    out = cal.predict(np.array([0.1, 0.9]))
    assert 0.0 < out[0] < out[1] < 1.0

    # Synthetic multi-year panel spanning 2014..2025 with both onset and continuation transitions
    panel = []
    rng = np.random.default_rng(7)
    for t_idx in range(28):
        ticker = f"CO{t_idx:02d}"
        for year in range(2014, 2026):
            bad = ((t_idx + year) % 5 == 0) or (t_idx < 6 and year % 2 == 0)
            noise = float(rng.normal(0, 10))
            panel.append({
                "ticker": ticker, "year": year, "exchange": "HOSE", "entity_type": "non_financial",
                "total_assets": 1000.0 + 10.0 * t_idx,
                "current_assets": 450.0, "current_liabilities": 250.0 + (120.0 if bad else 0.0),
                "liabilities": 500.0 + (200.0 if bad else 0.0), "inventories": 80.0, "equity": 500.0,
                "separate_noncontrolling_interest": 0.0, "cash": 90.0 if not bad else 15.0,
                "retained_earnings": 120.0 if not bad else -50.0,
                "revenue": 900.0, "net_income": -40.0 if bad else 60.0 + noise,
                "cfo": -20.0 if bad else 80.0,
                "pretax_income": (-50.0 if bad else 70.0) + noise * 0.2,
                "interest_expense": -30.0,
                "is_ebit": 10.0,
            })
    raw_df = pd.DataFrame(panel)
    splits = split_distress_v3(add_v3_labels(build_features_from_statements(raw_df)))
    assert int(splits["train"]["target_year"].max()) < int(splits["validation"]["year"].min())
    assert int(splits["validation"]["target_year"].max()) < int(splits["test"]["year"].min())

    with TemporaryDirectory() as tmp:
        out_dir = train_distress_v3(output_root=Path(tmp), raw_df=raw_df, n_bootstrap=100, seed=42)
        manifest = out_dir / "manifest.sha256"
        assert manifest.is_file()
        for line in manifest.read_text(encoding="utf-8").splitlines():
            expected_sha, name = line.split("  ", 1)
            assert hashlib.sha256((out_dir / name).read_bytes()).hexdigest() == expected_sha
        metrics = json.loads((out_dir / "metrics.json").read_text(encoding="utf-8"))
        assert set(metrics) == {"onset", "continuation"}
        assert "cluster_bootstrap_2000_vs_best_baseline" in metrics["onset"]
