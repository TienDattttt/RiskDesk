"""Honest HOSE/HNX v3 research & benchmark pipeline (VAS EBIT + onset/continuation + out-of-fold calibration)."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    fbeta_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler

from research.distress_v3.features import (
    DEFAULT_PARQUET_DIR,
    V3_FEATURE_NAMES,
    build_features_from_statements,
    load_parquet_statements,
)
from research.distress_v3.labels import add_v3_labels, split_distress_v3


class PlattCalibrator:
    """Validation-only sigmoid calibrator mapping raw model probabilities to calibrated probabilities."""

    def __init__(self) -> None:
        self._lr = LogisticRegression(C=1.0, solver="lbfgs")

    @staticmethod
    def _to_logit(probs: np.ndarray) -> np.ndarray:
        clipped = np.clip(np.asarray(probs, dtype=float), 1e-6, 1.0 - 1e-6)
        return np.log(clipped / (1.0 - clipped)).reshape(-1, 1)

    def fit(self, probs: np.ndarray, y: np.ndarray) -> PlattCalibrator:
        self._lr.fit(self._to_logit(probs), np.asarray(y, dtype=int))
        return self

    def predict(self, probs: np.ndarray) -> np.ndarray:
        return self._lr.predict_proba(self._to_logit(probs))[:, 1]


def fit_platt_calibrator(val_probs: np.ndarray, y_val: np.ndarray) -> PlattCalibrator:
    return PlattCalibrator().fit(val_probs, y_val)


def expected_calibration_error(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> float:
    y = np.asarray(y_true, dtype=int)
    p = np.asarray(probs, dtype=float)
    if len(y) == 0:
        return 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for idx in range(n_bins):
        lo, hi = bins[idx], bins[idx + 1]
        mask = (p >= lo) & (p <= hi if idx == n_bins - 1 else p < hi)
        if not np.any(mask):
            continue
        ece += (np.sum(mask) / len(y)) * abs(float(np.mean(y[mask])) - float(np.mean(p[mask])))
    return float(ece)


def choose_f2_threshold(y_true: np.ndarray, scores: np.ndarray) -> float:
    y = np.asarray(y_true, dtype=int)
    s = np.asarray(scores, dtype=float)
    thresholds = np.unique(s)
    best_f2 = -1.0
    best_prec = -1.0
    best_thr = float(thresholds[0])
    for thr in thresholds:
        pred = s >= thr
        f2 = float(fbeta_score(y, pred, beta=2, zero_division=0))
        prec = float(precision_score(y, pred, zero_division=0))
        if (f2, prec, float(thr)) > (best_f2, best_prec, best_thr):
            best_f2, best_prec, best_thr = f2, prec, float(thr)
    return best_thr


def compute_binary_metrics(y_true: np.ndarray, scores: np.ndarray, threshold: float, *, prob_space: bool = True) -> dict:
    y = np.asarray(y_true, dtype=int)
    s = np.asarray(scores, dtype=float)
    pred = s >= threshold
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel().tolist()
    result = {
        "n": int(len(y)),
        "positives": int(np.sum(y)),
        "prevalence": float(np.mean(y)),
        "AP": float(average_precision_score(y, s)),
        "ROC_AUC": float(roc_auc_score(y, s)),
        "precision": float(precision_score(y, pred, zero_division=0)),
        "recall": float(recall_score(y, pred, zero_division=0)),
        "F2": float(fbeta_score(y, pred, beta=2, zero_division=0)),
        "TN": int(tn),
        "FP": int(fp),
        "FN": int(fn),
        "TP": int(tp),
    }
    if prob_space:
        result["brier"] = float(brier_score_loss(y, np.clip(s, 0.0, 1.0)))
        result["ECE"] = expected_calibration_error(y, np.clip(s, 0.0, 1.0))
    return result


def cluster_bootstrap_delta(
    tickers: np.ndarray,
    y_true: np.ndarray,
    ml_scores: np.ndarray,
    ml_thr: float,
    base_scores: np.ndarray,
    base_thr: float,
    *,
    n_bootstrap: int = 2000,
    seed: int = 42,
) -> dict[str, dict[str, float | list[float]]]:
    frame = pd.DataFrame({
        "ticker": tickers,
        "y": np.asarray(y_true, dtype=int),
        "ml": np.asarray(ml_scores, dtype=float),
        "base": np.asarray(base_scores, dtype=float),
    })
    groups = [grp for _, grp in frame.groupby("ticker", sort=True)]
    rng = np.random.default_rng(seed)
    delta_ap: list[float] = []
    delta_f2: list[float] = []
    for _ in range(n_bootstrap):
        chosen = rng.integers(0, len(groups), len(groups))
        sample = pd.concat([groups[i] for i in chosen], ignore_index=True)
        ys = sample["y"].to_numpy()
        if len(np.unique(ys)) < 2:
            continue
        mls = sample["ml"].to_numpy()
        bs = sample["base"].to_numpy()
        delta_ap.append(float(average_precision_score(ys, mls) - average_precision_score(ys, bs)))
        ml_f2 = float(fbeta_score(ys, mls >= ml_thr, beta=2, zero_division=0))
        base_f2 = float(fbeta_score(ys, bs >= base_thr, beta=2, zero_division=0))
        delta_f2.append(ml_f2 - base_f2)
    return {
        "delta_AP": {
            "point": float(average_precision_score(y_true, ml_scores) - average_precision_score(y_true, base_scores)),
            "CI95": [float(x) for x in np.quantile(delta_ap, [0.025, 0.975])] if delta_ap else [0.0, 0.0],
            "iterations_valid": len(delta_ap),
        },
        "delta_F2": {
            "point": float(
                fbeta_score(y_true, ml_scores >= ml_thr, beta=2, zero_division=0)
                - fbeta_score(y_true, base_scores >= base_thr, beta=2, zero_division=0)
            ),
            "CI95": [float(x) for x in np.quantile(delta_f2, [0.025, 0.975])] if delta_f2 else [0.0, 0.0],
            "iterations_valid": len(delta_f2),
        },
    }


def _temporal_cv_folds(train_df: pd.DataFrame, y: np.ndarray, max_folds: int = 3) -> list[tuple[np.ndarray, np.ndarray]]:
    years = sorted(train_df["target_year"].astype(int).unique())
    folds: list[tuple[np.ndarray, np.ndarray]] = []
    for valid_year in years:
        tr_idx = np.flatnonzero(train_df["target_year"].astype(int).to_numpy() < valid_year)
        va_idx = np.flatnonzero(train_df["target_year"].astype(int).to_numpy() == valid_year)
        if len(tr_idx) == 0 or len(va_idx) == 0:
            continue
        if len(np.unique(y[tr_idx])) == 2 and len(np.unique(y[va_idx])) == 2:
            folds.append((tr_idx, va_idx))
    if not folds:
        raise ValueError("Cannot construct temporal expanding CV fold containing both classes")
    return folds[-max_folds:]


def _train_stage(
    stage_name: str,
    target_col: str,
    splits: dict[str, pd.DataFrame],
    feature_cols: list[str],
    output_dir: Path,
    *,
    n_bootstrap: int = 2000,
    seed: int = 42,
) -> dict:
    train_df = splits["train"].dropna(subset=[target_col]).reset_index(drop=True)
    val_df = splits["validation"].dropna(subset=[target_col]).reset_index(drop=True)
    test_df = splits["test"].dropna(subset=[target_col]).reset_index(drop=True)

    y_tr = train_df[target_col].astype(int).to_numpy()
    y_val = val_df[target_col].astype(int).to_numpy()
    y_te = test_df[target_col].astype(int).to_numpy()
    folds = _temporal_cv_folds(train_df, y_tr)

    def make_pipe(est: BaseEstimator, *, scale: bool = False) -> Pipeline:
        return Pipeline([
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scale", RobustScaler() if scale else "passthrough"),
            ("model", est),
        ])

    candidates = {
        "logistic_regression": (
            make_pipe(LogisticRegression(max_iter=3000, random_state=seed), scale=True),
            {"model__C": [0.1, 1.0, 10.0], "model__class_weight": [None, "balanced"]},
        ),
        "hist_gradient_boosting": (
            make_pipe(HistGradientBoostingClassifier(max_iter=150, early_stopping=False, random_state=seed)),
            {"model__learning_rate": [0.05, 0.1], "model__max_leaf_nodes": [7, 15], "model__class_weight": [None, "balanced"]},
        ),
        "random_forest": (
            make_pipe(RandomForestClassifier(n_estimators=200, n_jobs=1, random_state=seed)),
            {"model__max_depth": [6, None], "model__min_samples_leaf": [5, 15], "model__class_weight": [None, "balanced"]},
        ),
    }

    cv_summary = []
    fitted = {}
    for order, (name, (pipe, grid)) in enumerate(candidates.items()):
        search = GridSearchCV(pipe, grid, scoring="average_precision", cv=folds, n_jobs=1, error_score="raise")
        search.fit(train_df[feature_cols], y_tr)
        fitted[name] = search.best_estimator_
        cv_summary.append({"name": name, "AP": float(search.best_score_), "params": search.best_params_, "order": order})

    cv_summary.sort(key=lambda item: (-item["AP"], item["order"]))
    winner = cv_summary[0]["name"]
    estimator = fitted[winner]

    raw_val = estimator.predict_proba(val_df[feature_cols])[:, 1]
    calibrator = fit_platt_calibrator(raw_val, y_val)
    cal_val = calibrator.predict(raw_val)
    thr_cal = choose_f2_threshold(y_val, cal_val)

    raw_test = estimator.predict_proba(test_df[feature_cols])[:, 1]
    cal_test = calibrator.predict(raw_test)

    # Baselines: validation-tuned thresholds, test-evaluated
    val_altman = (-val_df["altman_z"]).fillna(float((-val_df["altman_z"]).median() or 0.0)).to_numpy()
    test_altman = (-test_df["altman_z"]).fillna(float((-val_df["altman_z"]).median() or 0.0)).to_numpy()
    altman_thr = choose_f2_threshold(y_val, val_altman)

    val_gap = val_df["interest_ebit_vas_gap_to_assets"].fillna(float(val_df["interest_ebit_vas_gap_to_assets"].median() or 0.0)).to_numpy()
    test_gap = test_df["interest_ebit_vas_gap_to_assets"].fillna(float(val_df["interest_ebit_vas_gap_to_assets"].median() or 0.0)).to_numpy()
    gap_thr = choose_f2_threshold(y_val, val_gap)

    ml_raw_metrics = compute_binary_metrics(y_te, raw_test, choose_f2_threshold(y_val, raw_val), prob_space=True)
    ml_cal_metrics = compute_binary_metrics(y_te, cal_test, thr_cal, prob_space=True)
    altman_metrics = compute_binary_metrics(y_te, test_altman, altman_thr, prob_space=False)
    gap_metrics = compute_binary_metrics(y_te, test_gap, gap_thr, prob_space=False)

    best_base_name, best_base_scores, best_base_thr, best_base_metrics = max(
        [
            ("altman_z_double_prime", test_altman, altman_thr, altman_metrics),
            ("interest_ebit_vas_gap_to_assets", test_gap, gap_thr, gap_metrics),
        ],
        key=lambda item: item[3]["AP"],
    )

    bootstrap = cluster_bootstrap_delta(
        test_df["ticker"].to_numpy(),
        y_te,
        cal_test,
        thr_cal,
        best_base_scores,
        best_base_thr,
        n_bootstrap=n_bootstrap,
        seed=seed,
    )
    beats_baseline_ci95 = bootstrap["delta_AP"]["CI95"][0] > 0
    status = "staging_candidate" if beats_baseline_ci95 else "research_only_below_gate"

    stage_summary = {
        "stage": stage_name,
        "status": status,
        "winner": winner,
        "threshold_calibrated": thr_cal,
        "splits": {
            "train": {"n": int(len(y_tr)), "positives": int(np.sum(y_tr))},
            "validation": {"n": int(len(y_val)), "positives": int(np.sum(y_val))},
            "test": {"n": int(len(y_te)), "positives": int(np.sum(y_te))},
        },
        "cv": cv_summary,
        "validation_calibration": {
            "uncalibrated_brier": float(brier_score_loss(y_val, raw_val)),
            "uncalibrated_ECE": expected_calibration_error(y_val, raw_val),
            "calibrated_brier": float(brier_score_loss(y_val, cal_val)),
            "calibrated_ECE": expected_calibration_error(y_val, cal_val),
        },
        "test_ml_uncalibrated": ml_raw_metrics,
        "test_ml_calibrated": ml_cal_metrics,
        "baselines": {
            "altman_z_double_prime": altman_metrics,
            "interest_ebit_vas_gap_to_assets": gap_metrics,
        },
        "best_baseline": best_base_name,
        "cluster_bootstrap_2000_vs_best_baseline": bootstrap,
    }
    if beats_baseline_ci95:
        bundle = {
            "pipeline": estimator,
            "calibrator": calibrator,
            "feature_names": tuple(feature_cols),
            "threshold": thr_cal,
            "calibrated": True,
            "stage": stage_name,
        }
        joblib.dump(bundle, output_dir / f"{stage_name}_staging_model.joblib")
    return stage_summary


def train_distress_v3(
    data_dir: Path = DEFAULT_PARQUET_DIR,
    output_root: Path = Path("artifacts"),
    *,
    raw_df: pd.DataFrame | None = None,
    n_bootstrap: int = 2000,
    seed: int = 42,
) -> Path:
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%SZ")
    output_dir = output_root / f"distress-v3-{run_id}"
    output_dir.mkdir(parents=True, exist_ok=True)

    source = raw_df if raw_df is not None else load_parquet_statements(data_dir)
    features_df = build_features_from_statements(source)
    labeled_df = add_v3_labels(features_df)
    splits = split_distress_v3(labeled_df)

    # Assert strict no-leakage split invariants
    if not splits["train"].empty and not splits["validation"].empty:
        assert int(splits["train"]["target_year"].max()) < int(splits["validation"]["year"].min())
    if not splits["validation"].empty and not splits["test"].empty:
        assert int(splits["validation"]["target_year"].max()) < int(splits["test"]["year"].min())

    feature_cols = list(V3_FEATURE_NAMES)
    stages = {
        "onset": _train_stage("onset", "y_onset", splits, feature_cols, output_dir, n_bootstrap=n_bootstrap, seed=seed),
        "continuation": _train_stage(
            "continuation", "y_continuation", splits, feature_cols, output_dir, n_bootstrap=n_bootstrap, seed=seed,
        ),
    }

    metadata = {
        "run_id": run_id,
        "created_utc": now.isoformat(),
        "ebit_definition": "pretax_income + normalized_interest (Circular 200 VAS; separate from vendor is_ebit)",
        "features": feature_cols,
        "feature_count": len(feature_cols),
        "split_windows": {"train_target": "<=2020", "embargo_1": "2021", "validation_target": "2022", "embargo_2": "2023", "test_target": "2024-2025"},
        "stages": {name: {"status": res["status"], "winner": res["winner"]} for name, res in stages.items()},
    }
    selection = {name: {"winner": res["winner"], "cv": res["cv"], "threshold": res["threshold_calibrated"]} for name, res in stages.items()}
    metrics = stages

    (output_dir / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    (output_dir / "selection.json").write_text(json.dumps(selection, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    (output_dir / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    lines = [
        f"# HOSE/HNX Distress v3 Experiment (`{run_id}`)",
        "",
        "- **EBIT Definition:** `pretax_income + normalized_interest` (Circular 200 VAS)",
        "- **Features:** 26 ratios (13 base + 13 strict consecutive-year lag1)",
        "",
        "## Results vs Baselines (Test Target Years 2024–2025)",
        "",
        "| Stage | Status | Winner | Test AP (ML) | Best Baseline | Test AP (Base) | ΔAP 95% CI (2000 cluster boot) | Brier Cal | ECE Cal |",
        "|---|---|---|---|---|---:|---|---:|---:|",
    ]
    for name, res in stages.items():
        ml = res["test_ml_calibrated"]
        best_base = res["best_baseline"]
        base_ap = res["baselines"][best_base]["AP"]
        ci = res["cluster_bootstrap_2000_vs_best_baseline"]["delta_AP"]["CI95"]
        lines.append(
            f"| {name} | `{res['status']}` | {res['winner']} | {ml['AP']:.4f} | `{best_base}` | {base_ap:.4f} | "
            f"[{ci[0]:+.4f}, {ci[1]:+.4f}] | {ml['brier']:.4f} | {ml['ECE']:.4f} |"
        )
    (output_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    manifest_lines = []
    for path in sorted(output_dir.iterdir()):
        if path.is_file() and path.name != "manifest.sha256":
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            manifest_lines.append(f"{digest}  {path.name}")
    (output_dir / "manifest.sha256").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")
    return output_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_PARQUET_DIR)
    parser.add_argument("--output-root", type=Path, default=Path("artifacts"))
    parser.add_argument("--n-bootstrap", type=int, default=2000)
    args = parser.parse_args()
    out = train_distress_v3(args.data_dir, args.output_root, n_bootstrap=args.n_bootstrap)
    print(out.as_posix(), flush=True)


if __name__ == "__main__":
    main()
