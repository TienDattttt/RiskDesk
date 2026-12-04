"""Import the verified financial snapshot and provision its runtime model."""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.load_universe import read_universe, store_universe
from app.db.session import acquire_transaction_lock, create_database_engine
from app.modules.bankruptcy.service import load_release as load_bankruptcy_release
from app.modules.inference.loader import LoadedModel, load_model
from app.modules.inference.service import ScoringService
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import (
    PRODUCTION,
    STAGING,
    US_BANKRUPTCY,
    VN_DISTRESS,
    artifact_root,
    get_production_version,
    load_registered_bankruptcy_release,
    load_registered_model,
)


RUNTIME = Path("release/runtime")
BANKRUPTCY_DIR = Path("release/bankruptcy")
BANKRUPTCY_FILES = (
    "manifest.json",
    "metadata.json",
    "feature_contract.json",
    "metrics.json",
    "examples.json",
    "selection.json",
    "model.joblib",
)
STATEMENTS = Path("data/raw/a86d37d960c74890d39299d3e400802f832cc789/data")
MODEL_FILE = RUNTIME / "financial_distress_model.joblib"
METADATA = RUNTIME / "run_summary.json"
SCORING_CSV = RUNTIME / "scoring_dataset.csv"


def file_digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify_snapshot(root: Path) -> dict[Path, str]:
    checksums = {}
    for line in (root / RUNTIME / "checksums.sha256").read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ", 1)
        relative = Path(name)
        path = (root / relative).resolve(strict=True)
        if not path.is_relative_to(root) or file_digest(path) != expected:
            raise ValueError(f"Release checksum mismatch: {name}")
        checksums[relative] = expected
    expected_files = {MODEL_FILE, METADATA, SCORING_CSV} | {
        STATEMENTS / statement / f"{exchange}.parquet"
        for statement in ("balance_sheet", "cash_flow", "income_statement") for exchange in ("HNX", "HSX")
    }
    if checksums.keys() != expected_files or set((root / STATEMENTS).glob("*/*.parquet")) != {
        root / relative for relative in expected_files if relative.suffix == ".parquet"
    }:
        raise ValueError("Release manifest does not match the financial snapshot")
    return checksums


def install_model(engine: Engine, settings: Settings, source: Path, model: LoadedModel, metadata: dict) -> str:
    root = artifact_root(settings)
    relative = Path("bundled") / model.artifact_sha256 / MODEL_FILE.name
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Bundled model must be stored under the model artifacts directory")

    with Session(engine) as session, session.begin():
        if not acquire_transaction_lock(session, "admin_model_promotion"):
            raise RuntimeError("Another model release is in progress")
        active = get_production_version(session, family=VN_DISTRESS)
        row = session.scalar(select(ModelVersion).where(ModelVersion.version == model.model_version))
        if row is not None and row.model_family != VN_DISTRESS:
            raise ValueError(f"Registered version {model.model_version} belongs to family {row.model_family}")
        if row is not None and row.artifact_sha256 != model.artifact_sha256:
            raise ValueError(f"Registered version {model.model_version} points to a different artifact")
        if row is not None and row.artifact_path != relative.as_posix():
            load_registered_model(row, settings)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.is_file() or file_digest(target) != model.artifact_sha256:
                temporary = None
                try:
                    with NamedTemporaryFile(dir=target.parent, delete=False) as file:
                        temporary = Path(file.name)
                        file.write(source.read_bytes())
                    if file_digest(temporary) != model.artifact_sha256:
                        raise ValueError("Release model changed while being installed")
                    temporary.chmod(0o644)
                    temporary.replace(target)
                finally:
                    if temporary is not None:
                        temporary.unlink(missing_ok=True)
        if row is None:
            metrics_payload = {
                **metadata["selected_test_metrics"],
                "baseline_delta_AP": metadata.get("baseline_delta_AP"),
                "baseline_delta_F2": metadata.get("baseline_delta_F2"),
                "limitations": metadata.get("limitations", []),
            }
            if "conditional_metrics" in metadata:
                metrics_payload["conditional_metrics"] = metadata["conditional_metrics"]
            row = ModelVersion(
                version=model.model_version, model_family=VN_DISTRESS, stage=STAGING, artifact_path=relative.as_posix(),
                artifact_sha256=model.artifact_sha256, feature_names=json.dumps(model.feature_names),
                threshold=model.threshold, metrics=json.dumps(metrics_payload, allow_nan=False),
                trained_at=datetime.fromisoformat(metadata["completed_utc"]).astimezone(UTC).replace(tzinfo=None),
            )
            session.add(row)
        if active is None:
            row.stage = PRODUCTION
            row.promoted_at = datetime.now(UTC).replace(tzinfo=None)
        return row.stage


def _copy_verified_file(source: Path, target: Path, expected_sha256: str | None = None) -> None:
    expected = expected_sha256 or file_digest(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and file_digest(target) == expected:
        return
    temporary = None
    try:
        with NamedTemporaryFile(dir=target.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(source.read_bytes())
        if file_digest(temporary) != expected:
            raise ValueError(f"Release file changed while being installed: {source.name}")
        temporary.chmod(0o644)
        temporary.replace(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def install_bankruptcy_model(engine: Engine, settings: Settings, source_dir: Path) -> dict[str, str]:
    release = load_bankruptcy_release(source_dir)
    root = artifact_root(settings)
    relative_dir = Path("bundled") / "bankruptcy" / release.digest
    target_dir = (root / relative_dir).resolve()
    if not target_dir.is_relative_to(root):
        raise ValueError("Bundled bankruptcy release must be stored under the model artifacts directory")
    relative_model = (relative_dir / "model.joblib").as_posix()
    version_name = str(release.metadata["model_version"])

    with Session(engine) as session, session.begin():
        if not acquire_transaction_lock(session, "admin_model_promotion"):
            raise RuntimeError("Another model release is in progress")
        active = get_production_version(session, family=US_BANKRUPTCY)
        row = session.scalar(select(ModelVersion).where(ModelVersion.version == version_name))
        if row is not None:
            if row.model_family != US_BANKRUPTCY:
                raise ValueError(f"Registered version {version_name} belongs to family {row.model_family}")
            if row.artifact_sha256 != release.digest:
                raise ValueError(f"Registered bankruptcy version {version_name} points to a different artifact")
            if row.artifact_path != relative_model:
                load_registered_bankruptcy_release(row, settings)
            else:
                for filename in BANKRUPTCY_FILES:
                    expected = release.digest if filename == "model.joblib" else None
                    _copy_verified_file(source_dir / filename, target_dir / filename, expected_sha256=expected)
        else:
            for filename in BANKRUPTCY_FILES:
                expected = release.digest if filename == "model.joblib" else None
                _copy_verified_file(source_dir / filename, target_dir / filename, expected_sha256=expected)
            trained_raw = release.metadata.get("completed_utc") or release.metadata.get("trained_at")
            if isinstance(trained_raw, str):
                trained_at = datetime.fromisoformat(trained_raw).astimezone(UTC).replace(tzinfo=None)
            else:
                trained_at = datetime.now(UTC).replace(tzinfo=None)
            feature_keys = [item["key"] for item in release.contract["features"]]
            row = ModelVersion(
                version=version_name,
                model_family=US_BANKRUPTCY,
                stage=STAGING,
                artifact_path=relative_model,
                artifact_sha256=release.digest,
                feature_names=json.dumps(feature_keys),
                threshold=float(release.metadata["threshold"]),
                metrics=json.dumps(release.metrics, allow_nan=False),
                trained_at=trained_at,
            )
            session.add(row)
        if active is None:
            row.stage = PRODUCTION
            row.promoted_at = datetime.now(UTC).replace(tzinfo=None)
        elif row.stage == STAGING:
            row.stage = STAGING
        load_registered_bankruptcy_release(row, settings)
        return {"model_version": row.version, "stage": row.stage}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    root = parser.parse_args().root.resolve()
    checksums = verify_snapshot(root)
    model = load_model(root / MODEL_FILE, expected_sha256=checksums[MODEL_FILE])
    ScoringService(model).validate_prediction()
    universe = read_universe(root / STATEMENTS, root / SCORING_CSV, model)
    metadata = json.loads((root / METADATA).read_text(encoding="utf-8"))
    settings = get_settings()
    engine = create_database_engine(settings.database_url, pooled=False)
    try:
        stage = install_model(engine, settings, root / MODEL_FILE, model, metadata)
        bankruptcy = install_bankruptcy_model(engine, settings, root / BANKRUPTCY_DIR)
        counts = store_universe(engine, universe, model, redis_url=settings.redis_url)
    finally:
        engine.dispose()
    print(json.dumps({
        "model_version": model.model_version,
        "stage": stage,
        "inserted_or_enriched": counts,
        "bankruptcy": bankruptcy,
    }))


if __name__ == "__main__":
    main()
