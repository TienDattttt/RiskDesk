"""Register a trusted sklearn artifact and notebook metrics as a staging model."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from shutil import copyfile, rmtree
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import create_database_engine
from app.modules.inference.loader import load_model
from app.modules.inference.service import ScoringService
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import STAGING, artifact_root
from app.modules.watchlist.schemas import validate_nvarchar


def register_model(engine: Engine, settings: Settings, source: Path, metadata_path: Path) -> ModelVersion:
    metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
    if not isinstance(metadata, dict):
        raise ValueError("Metadata must be a JSON object")
    version = metadata.get("model_version", metadata.get("run_id"))
    if not isinstance(version, str) or not version.strip() or version != version.strip():
        raise ValueError("Metadata requires a model_version or run_id")
    validate_nvarchar(version, max_units=50)
    metrics = metadata.get("metrics", metadata.get("selected_test_metrics"))
    if not isinstance(metrics, dict):
        raise ValueError("Metadata requires a metrics object")
    metrics_json = json.dumps(metrics, allow_nan=False)
    timestamp = metadata.get("trained_at", metadata.get("completed_utc"))
    if not isinstance(timestamp, str):
        raise ValueError("Metadata requires trained_at or completed_utc")
    trained_at = datetime.fromisoformat(timestamp)
    if trained_at.tzinfo is None:
        raise ValueError("Training timestamp must include a time zone")

    root = artifact_root(settings)
    registered = (root / "registered").resolve()
    if not registered.is_relative_to(root):
        raise ValueError("Registration directory must be under the model artifacts root")
    try:
        registered.mkdir(parents=True)
    except FileExistsError:
        if not registered.is_dir():
            raise
    else:
        registered.chmod(0o755)
    destination = registered / uuid4().hex
    with TemporaryDirectory(dir=registered, prefix=".register-") as staging:
        staging_path = Path(staging)
        artifact = staging_path / "model.pkl"
        copyfile(source, artifact)
        # Use the notebook sidecar for models that do not embed their full contract.
        sidecar = {key: metadata[key] for key in ("feature_names", "threshold") if key in metadata}
        sidecar["model_version"] = version
        sidecar_path = artifact.with_suffix(".metadata.json")
        sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
        model = load_model(artifact, registered_version=version)
        ScoringService(model).validate_prediction()

        try:
            with Session(engine, expire_on_commit=False) as session, session.begin():
                if session.scalar(select(ModelVersion.id).where(ModelVersion.version == version)) is not None:
                    raise ValueError(f"Model version already registered: {version}")
                row = ModelVersion(
                    version=version, stage=STAGING, artifact_path=(destination / artifact.name).relative_to(root).as_posix(),
                    artifact_sha256=model.artifact_sha256, metrics=metrics_json, feature_names=json.dumps(model.feature_names),
                    threshold=model.threshold, trained_at=trained_at.astimezone(UTC).replace(tzinfo=None),
                )
                session.add(row)
                session.flush()
                # API and worker can have a different UID from the registrar.
                artifact.chmod(0o644)
                sidecar_path.chmod(0o644)
                staging_path.chmod(0o755)
                staging_path.rename(destination)
        except IntegrityError as exc:
            if destination.exists():
                rmtree(destination)
            raise ValueError(f"Could not register model version: {version}") from exc
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    args = parser.parse_args()
    settings = get_settings()
    engine = create_database_engine(settings.database_url, pooled=False)
    try:
        row = register_model(engine, settings, args.model, args.metadata)
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        parser.exit(1, f"Model registration failed: {exc}\n")
    finally:
        engine.dispose()
    print(json.dumps({"id": row.id, "version": row.version, "stage": row.stage, "artifact_path": row.artifact_path}))


if __name__ == "__main__":
    main()
