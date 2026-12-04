"""Train and benchmark scale-invariant US bankruptcy ratio v2 models against Altman Z (1968) and raw v1."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.calibration import CalibratedClassifierCV
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.frozen import FrozenEstimator
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler

from research.bankruptcy.labels import label_dataset, split_dataset
from research.bankruptcy.ratios import RATIO_NAMES, USBankruptcyRatioTransformer, altman_z_1968_scores
from research.bankruptcy.train import EXPECTED_HASH, FEATURES, GROUPS, NAMES, choose_threshold, metrics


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


def _group_disjoint_temporal_folds(train_df: pd.DataFrame, y: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    folds: list[tuple[np.ndarray, np.ndarray]] = []
    for cutoff, valid in [(2004, 2006), (2006, 2008), (2008, 2010)]:
        a = np.flatnonzero(train_df["target_year"].le(cutoff))
        b = np.flatnonzero(train_df["target_year"].eq(valid))
        if len(a) == 0 or len(b) == 0:
            continue
        seen_companies = set(train_df.iloc[a]["company_name"])
        b_unseen = np.array([idx for idx in b if train_df.iloc[idx]["company_name"] not in seen_companies], dtype=int)
        val_idx = b_unseen if len(b_unseen) > 0 and len(np.unique(y[b_unseen])) == 2 else b
        if set(y[a]) == {0, 1} and set(y[val_idx]) == {0, 1}:
            folds.append((a, val_idx))
    if not folds:
        raise ValueError("Temporal CV folds lack both outcome classes")
    return folds


def train_ratios(
    input_path: Path,
    output_dir: Path,
    *,
    expected_hash: str | None = EXPECTED_HASH,
    seed: int = 42,
) -> Path:
    raw_bytes = input_path.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    if expected_hash is not None and digest != expected_hash:
        raise ValueError("Source hash differs from audited Kaggle snapshot")

    raw = pd.read_csv(input_path)
    if raw[FEATURES].isna().any().any() or not np.isfinite(raw[FEATURES].to_numpy()).all():
        raise ValueError("Source contains missing/non-finite financial inputs")

    data = label_dataset(raw)
    parts = split_dataset(data)
    output_dir.mkdir(parents=True, exist_ok=True)
    split_summary = {
        name: {
            "rows": int(len(part)),
            "companies": int(part["company_name"].nunique()),
            "positives": int(part["target"].sum()),
            "target_min": int(part["target_year"].min()),
            "target_max": int(part["target_year"].max()),
        }
        for name, part in parts.items()
    }
    for part in parts.values():
        if set(part["target"]) != {0, 1}:
            raise ValueError("Split must contain both classes")
    if not (parts["train"]["target_year"].max() < parts["validation"]["year"].min()
            and parts["validation"]["target_year"].max() < parts["test"]["year"].min()):
        raise ValueError("Split leaks outcome years")

    train_df = parts["train"].reset_index(drop=True)
    val_df = parts["validation"].reset_index(drop=True)
    test_df = parts["test"].reset_index(drop=True)

    ratio_transformer = USBankruptcyRatioTransformer().fit(train_df[FEATURES])
    x_tr_ratios = ratio_transformer.transform(train_df[FEATURES])
    x_val_ratios = ratio_transformer.transform(val_df[FEATURES])
    x_te_ratios = ratio_transformer.transform(test_df[FEATURES])

    y_tr = train_df["target"].astype(int).to_numpy()
    y_val = val_df["target"].astype(int).to_numpy()
    y_te = test_df["target"].astype(int).to_numpy()
    folds = _group_disjoint_temporal_folds(train_df, y_tr)

    def ratio_pipeline(est, *, scale: bool = False) -> Pipeline:
        return Pipeline([
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scale", RobustScaler() if scale else "passthrough"),
            ("model", est),
        ])

    candidates = {
        "logistic_regression": (
            ratio_pipeline(LogisticRegression(max_iter=3000, random_state=seed), scale=True),
            {"model__C": [0.1, 1.0, 10.0], "model__class_weight": [None, "balanced"]},
        ),
        "hist_gradient_boosting": (
            ratio_pipeline(HistGradientBoostingClassifier(max_iter=150, early_stopping=False, random_state=seed)),
            {"model__learning_rate": [0.05, 0.1], "model__max_leaf_nodes": [7, 15], "model__class_weight": [None, "balanced"]},
        ),
        "random_forest": (
            ratio_pipeline(RandomForestClassifier(n_estimators=200, n_jobs=1, random_state=seed)),
            {"model__max_depth": [6, None], "model__min_samples_leaf": [5, 15], "model__class_weight": [None, "balanced"]},
        ),
    }

    cv = []
    fitted = {}
    for order, (name, (pipe, grid)) in enumerate(candidates.items()):
        search = GridSearchCV(pipe, grid, scoring="average_precision", cv=folds, n_jobs=1, error_score="raise")
        search.fit(x_tr_ratios, y_tr)
        fitted[name] = search.best_estimator_
        cv.append({"name": name, "AP": float(search.best_score_), "params": search.best_params_, "order": order})

    cv.sort(key=lambda item: (-item["AP"], item["order"]))
    winner = cv[0]["name"]
    inner_model = fitted[winner]

    calibrated_clf = CalibratedClassifierCV(FrozenEstimator(inner_model), method="sigmoid")
    calibrated_clf.fit(x_val_ratios, y_val)
    final_pipeline = Pipeline([
        ("ratios", ratio_transformer),
        ("model", calibrated_clf),
    ])

    vs = final_pipeline.predict_proba(val_df[FEATURES])[:, 1]
    threshold = choose_threshold(y_val, vs)

    (output_dir / "selection.json").write_text(
        json.dumps({"winner": winner, "cv": cv, "threshold": threshold, "seed": seed, "split": split_summary}, indent=2),
        encoding="utf-8",
        newline="\n",
    )

    ts = final_pipeline.predict_proba(test_df[FEATURES])[:, 1]
    report = metrics(y_te, ts, threshold)
    report["ECE"] = expected_calibration_error(y_te, ts)
    baseline = DummyClassifier(strategy="prior").fit(train_df[FEATURES], y_tr)
    report["baseline"] = metrics(y_te, baseline.predict_proba(test_df[FEATURES])[:, 1], threshold)
    report["validation"] = metrics(y_val, vs, threshold)
    report["validation"]["ECE"] = expected_calibration_error(y_val, vs)

    seen = set(train_df["company_name"]) | set(val_df["company_name"])
    unseen_mask = ~test_df["company_name"].isin(seen)
    report["seen_company_overlap_ratio"] = float((~unseen_mask).mean())
    report["unseen_companies"] = {"rows": int(unseen_mask.sum()), "positives": int(y_te[unseen_mask].sum())}
    if len(set(y_te[unseen_mask])) == 2:
        unseen_m = metrics(y_te[unseen_mask], ts[unseen_mask], threshold)
        unseen_m["ECE"] = expected_calibration_error(y_te[unseen_mask], ts[unseen_mask])
        report["unseen_companies"]["metrics"] = unseen_m

    report["by_target_year"] = {
        str(int(yr)): metrics(y_te[test_df["target_year"].eq(yr)], ts[test_df["target_year"].eq(yr)], threshold)
        for yr in sorted(test_df["target_year"].unique())
    }

    # Benchmark against Altman Z (1968) and raw dollar-level RandomForest v1 baseline
    raw_z_val = altman_z_1968_scores(val_df[FEATURES])
    raw_z_te = altman_z_1968_scores(test_df[FEATURES])
    z_risk_val = np.where(np.isfinite(raw_z_val), -raw_z_val, np.nanmedian(-raw_z_val[np.isfinite(raw_z_val)]) if np.any(np.isfinite(raw_z_val)) else 0.0)
    z_risk_te = np.where(np.isfinite(raw_z_te), -raw_z_te, np.nanmedian(-raw_z_val[np.isfinite(raw_z_val)]) if np.any(np.isfinite(raw_z_val)) else 0.0)
    z_risk_val = 1.0 / (1.0 + np.exp(-np.clip(z_risk_val, -20.0, 20.0)))
    z_risk_te = 1.0 / (1.0 + np.exp(-np.clip(z_risk_te, -20.0, 20.0)))
    z_thr = choose_threshold(y_val, z_risk_val)
    altman_test_metrics = metrics(y_te, z_risk_te, z_thr)
    altman_test_metrics["ECE"] = expected_calibration_error(y_te, z_risk_te)

    raw_v1 = Pipeline([
        ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("model", RandomForestClassifier(n_estimators=200, min_samples_leaf=15, n_jobs=1, random_state=seed)),
    ]).fit(train_df[FEATURES], y_tr)
    raw_v1_val = raw_v1.predict_proba(val_df[FEATURES])[:, 1]
    raw_v1_te = raw_v1.predict_proba(test_df[FEATURES])[:, 1]
    raw_v1_thr = choose_threshold(y_val, raw_v1_val)
    raw_v1_metrics = metrics(y_te, raw_v1_te, raw_v1_thr)
    raw_v1_metrics["ECE"] = expected_calibration_error(y_te, raw_v1_te)

    comparison = {
        "us_bankruptcy_ratio_v2": report,
        "altman_z_1968": {
            "all_test": altman_test_metrics,
            "unseen_companies": metrics(y_te[unseen_mask], z_risk_te[unseen_mask], z_thr) if len(set(y_te[unseen_mask])) == 2 else None,
        },
        "raw_v1_baseline": {
            "all_test": raw_v1_metrics,
            "unseen_companies": metrics(y_te[unseen_mask], raw_v1_te[unseen_mask], raw_v1_thr) if len(set(y_te[unseen_mask])) == 2 else None,
        },
    }
    (output_dir / "comparison.json").write_text(json.dumps(comparison, indent=2), encoding="utf-8", newline="\n")

    version = "us_bankruptcy_ratio_v2-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = "Inferred Chapter 7/11 event in next fiscal year under source dataset convention"
    joblib.dump(
        {
            "pipeline": final_pipeline,
            "feature_names": FEATURES,
            "derived_ratios": RATIO_NAMES,
            "threshold": threshold,
            "model_version": version,
            "target_definition": target,
            "scale_invariant": True,
        },
        output_dir / "model.joblib",
    )

    contract = {
        "input_unit": "dataset_native",
        "unit_verified": True,
        "unit_label": "Mọi đơn vị tiền tệ nhất quán theo kỳ (mô hình bất biến quy mô theo tỷ số)",
        "unit_notice": "Mô hình tỷ số v2 bất biến với hệ số nhân tiền tệ dương trong cùng hồ sơ; nhãn vẫn tái dựng theo bộ dữ liệu Mỹ.",
        "features": [
            {
                "key": k,
                "label": n,
                "group": g,
                "nonnegative": bool(train_df[k].ge(0).all()),
                "training_min": float(train_df[k].min()),
                "training_max": float(train_df[k].max()),
            }
            for k, n, g in zip(FEATURES, NAMES, GROUPS, strict=True)
        ],
    }
    (output_dir / "feature_contract.json").write_text(json.dumps(contract, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    now_iso = datetime.now(timezone.utc).isoformat()
    metadata = {
        "model_version": version,
        "model_family": "us_bankruptcy",
        "winner": winner,
        "threshold": threshold,
        "source_sha256": digest,
        "calibrated": True,
        "scale_invariant": True,
        "trained_at": now_iso,
        "target_definition": target,
        "horizon_basis": "fiscal_year_dataset_convention",
        "evidence_level": "aggregate_consistent",
        "research_only": True,
        "python": platform.python_version(),
        "sklearn": sklearn.__version__,
        "split": split_summary,
        "limitations": [
            "Inferred event years; not independently verified legal events",
            "No publication timestamps; not a point-in-time or 12-month backtest",
            "Not validated on Vietnamese Chapter-equivalent bankruptcies",
        ],
        "trained_until_target_year": int(train_df["target_year"].max()),
        "primary_test_target_years": sorted(int(yr) for yr in test_df["target_year"].unique()),
    }
    (output_dir / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    (output_dir / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8", newline="\n")

    examples = []
    for label in (0, 1):
        row = train_df.loc[train_df["target"].astype(int).eq(label)].iloc[0]
        examples.append({"name": f"Mẫu nghiên cứu {len(examples) + 1}", "report_year": int(row["year"]), "features": {k: float(row[k]) for k in FEATURES}})
    (output_dir / "examples.json").write_text(json.dumps(examples, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    # Keep manifest keys exact for app.modules.bankruptcy.service.load_release()
    manifest_files = ["model.joblib", "metadata.json", "feature_contract.json", "metrics.json", "examples.json", "selection.json"]
    manifest = {name: hashlib.sha256((output_dir / name).read_bytes()).hexdigest() for name in manifest_files}
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8", newline="\n")

    reloaded = joblib.load(output_dir / "model.joblib")["pipeline"]
    np.testing.assert_allclose(reloaded.predict_proba(test_df[FEATURES]), final_pipeline.predict_proba(test_df[FEATURES]), rtol=0, atol=1e-12)
    return output_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = train_ratios(args.input, args.output)
    print(out.as_posix(), flush=True)


if __name__ == "__main__":
    main()
