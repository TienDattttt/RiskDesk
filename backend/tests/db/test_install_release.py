import hashlib
import json
from pathlib import Path
from shutil import copytree

import joblib
import pandas as pd
import pytest
from sklearn.metrics import confusion_matrix
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.db.install_release import MODEL_FILE, METADATA, SCORING_CSV, STATEMENTS, install_model, verify_snapshot
from app.db.load_universe import Universe, store_universe
from app.modules.companies.models import Company, FinancialFeature
from app.modules.inference.loader import load_model
from app.modules.model_versions.models import ModelVersion
from app.modules.scores.models import Score
from app.modules.users.models import User


REPO_ROOT = Path(__file__).resolve().parents[3]


def test_verify_snapshot_rejects_tampered_checksum(tmp_path):
    snapshot = tmp_path / "snapshot"
    copytree(REPO_ROOT / "release" / "runtime", snapshot / "release" / "runtime")
    data_root = REPO_ROOT if (REPO_ROOT / STATEMENTS).is_dir() else Settings().model_path.parents[2]
    copytree(data_root / STATEMENTS, snapshot / STATEMENTS)
    verified = verify_snapshot(snapshot)
    assert SCORING_CSV in verified

    cs_path = snapshot / "release" / "runtime" / "checksums.sha256"
    cs_path.write_text(
        cs_path.read_text(encoding="utf-8").replace(verified[SCORING_CSV], "0" * 64),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="checksum"):
        verify_snapshot(snapshot)


def test_scoring_dataset_reconciles_exact_run_summary_confusion_matrix():
    summary = json.loads((REPO_ROOT / METADATA).read_text(encoding="utf-8"))
    bundle = joblib.load(REPO_ROOT / MODEL_FILE)
    model = bundle["pipeline"]
    features = list(bundle["feature_names"])
    threshold = bundle["threshold"]

    df = pd.read_csv(REPO_ROOT / SCORING_CSV)
    nxt = df[["ticker", "year", "current_bad"]].rename(columns={"year": "next_year", "current_bad": "next_bad"})
    df["next_year"] = df["year"] + 1
    paired = df.merge(nxt, on=["ticker", "next_year"], how="inner")
    test_rows = paired[paired["year"].isin([2023, 2024])].copy()
    test_rows["target"] = ((test_rows["current_bad"] == 1) & (test_rows["next_bad"] == 1)).astype(int)

    probs = model.predict_proba(test_rows[features])[:, 1]
    tn, fp, fn, tp = confusion_matrix(test_rows["target"], probs >= threshold).ravel().tolist()
    expected = summary["selected_test_metrics"]
    assert len(test_rows) == int(expected["n"]) == 1261
    assert int(test_rows["target"].sum()) == int(expected["positives"]) == 203
    assert (tn, fp, fn, tp) == (int(expected["TN"]), int(expected["FP"]), int(expected["FN"]), int(expected["TP"]))


def test_install_model_persists_baseline_delta_and_store_universe_sets_shortfall(database, tmp_path):
    tables = [User.__table__, ModelVersion.__table__, Company.__table__, FinancialFeature.__table__, Score.__table__]
    Base.metadata.create_all(database, tables=tables)
    try:
        artifacts_dir = tmp_path / "artifacts"
        model_path = REPO_ROOT / MODEL_FILE
        settings = Settings(
            _env_file=None,
            env="test",
            database_url=database.url.render_as_string(hide_password=False),
            redis_url="redis://127.0.0.1:6379/1",
            model_path=model_path,
            model_artifacts_dir=artifacts_dir,
        )
        metadata = json.loads((REPO_ROOT / METADATA).read_text(encoding="utf-8"))
        digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
        loaded = load_model(model_path, expected_sha256=digest)
        stage = install_model(database, settings, model_path, loaded, metadata)
        assert stage == "production"

        with Session(database) as session:
            row = session.scalar(select(ModelVersion).where(ModelVersion.version == loaded.model_version))
            assert row is not None
            stored_metrics = json.loads(row.metrics)
            assert stored_metrics["baseline_delta_F2"] == pytest.approx(metadata["baseline_delta_F2"])
            assert stored_metrics["baseline_delta_AP"] == pytest.approx(metadata["baseline_delta_AP"])
            assert stored_metrics["limitations"] == metadata["limitations"]

        universe = Universe(
            companies={"AAA": "HOSE", "BBB": "HNX"},
            features={
                ("AAA", 2024): {"reported_financials": {"ebit": 10.0, "interest_expense": -25.0}},
                ("BBB", 2024): {"reported_financials": {"ebit": 50.0, "interest_expense": -20.0}},
            },
            scores={("AAA", 2024): 0.85, ("BBB", 2024): 0.05},
        )
        counts = store_universe(database, universe, loaded)
        assert counts["scores"] == 2

        with Session(database) as session:
            rows = {
                ticker: shortfall
                for ticker, shortfall in session.execute(
                    select(Company.ticker, Score.current_interest_shortfall)
                    .join(Company, Company.id == Score.company_id)
                ).all()
            }
            assert rows == {"AAA": True, "BBB": False}
    finally:
        Base.metadata.drop_all(database, tables=tables)
