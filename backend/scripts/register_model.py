"""Register a trusted sklearn artifact and notebook metrics as a staging model."""

import argparse
import json
import re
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
from app.modules.bankruptcy.service import load_release
from app.modules.inference.loader import expected_model_sha256, load_model
from app.modules.inference.service import ScoringService
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import (
    MODEL_FAMILIES,
    STAGING,
    US_BANKRUPTCY,
    VN_DISTRESS,
    artifact_root,
)
from app.modules.watchlist.schemas import validate_nvarchar


_BANKRUPTCY_FILES = (
    "manifest.json",
    "metadata.json",
    "feature_contract.json",
    "metrics.json",
    "examples.json",
    "selection.json",
    "model.joblib",
)


def _trained_at_from_metadata(metadata: dict, version: str) -> datetime:
    timestamp = metadata.get("trained_at", metadata.get("completed_utc"))
    if isinstance(timestamp, str):
        trained_at = datetime.fromisoformat(timestamp)
        if trained_at.tzinfo is None:
            raise ValueError("Training timestamp must include a time zone")
        return trained_at.astimezone(UTC).replace(tzinfo=None)
    if match := re.search(r"(\d{8}T\d{6}Z)$", version):
        return datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ")
    raise ValueError("Metadata requires trained_at or completed_utc")


def register_model(
    engine: Engine,
    settings: Settings,
    source: Path,
    metadata_path: Path,
    *,
    model_family: str = VN_DISTRESS,
) -> ModelVersion:
    if model_family not in MODEL_FAMILIES:
        raise ValueError(f"Unsupported model_family: {model_family}")

    metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
    if not isinstance(metadata, dict):
        raise ValueError("Metadata must be a JSON object")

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
        if model_family == US_BANKRUPTCY:
            release_dir = source.parent.resolve()
            release = load_release(release_dir)
            version = str(metadata.get("model_version") or release.metadata["model_version"]).strip()
            validate_nvarchar(version, max_units=50)
            if version != release.metadata["model_version"]:
                raise ValueError("Bankruptcy model_version must match metadata.json")
            metrics_json = json.dumps(release.metrics, allow_nan=False)
            trained_at = _trained_at_from_metadata(metadata, version)
            feature_names = json.dumps([item["key"] for item in release.contract["features"]])
            threshold = float(release.metadata["threshold"])
            artifact_sha256 = release.digest
            for filename in _BANKRUPTCY_FILES:
                target_file = staging_path / filename
                copyfile(release_dir / filename, target_file)
                target_file.chmod(0o644)
            artifact_rel = (destination / "model.joblib").relative_to(root).as_posix()
        else:
            version = metadata.get("model_version", metadata.get("run_id"))
            if not isinstance(version, str) or not version.strip() or version != version.strip():
                raise ValueError("Metadata requires a model_version or run_id")
            validate_nvarchar(version, max_units=50)
            metrics = metadata.get("metrics", metadata.get("selected_test_metrics"))
            if not isinstance(metrics, dict):
                raise ValueError("Metadata requires a metrics object")
            metrics_json = json.dumps(metrics, allow_nan=False)
            trained_at = _trained_at_from_metadata(metadata, version)
            expected_sha256 = expected_model_sha256(source)

            artifact = staging_path / "model.pkl"
            copyfile(source, artifact)
            # Use the notebook sidecar for models that do not embed their full contract.
            sidecar = {key: metadata[key] for key in ("feature_names", "threshold") if key in metadata}
            sidecar["model_version"] = version
            sidecar_path = artifact.with_suffix(".metadata.json")
            sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
            model = load_model(artifact, registered_version=version, expected_sha256=expected_sha256)
            ScoringService(model).validate_prediction()
            artifact.chmod(0o644)
            sidecar_path.chmod(0o644)
            feature_names = json.dumps(model.feature_names)
            threshold = model.threshold
            artifact_sha256 = model.artifact_sha256
            artifact_rel = (destination / artifact.name).relative_to(root).as_posix()

        try:
            with Session(engine, expire_on_commit=False) as session, session.begin():
                if session.scalar(select(ModelVersion.id).where(ModelVersion.version == version)) is not None:
                    raise ValueError(f"Model version already registered: {version}")
                row = ModelVersion(
                    version=version,
                    model_family=model_family,
                    stage=STAGING,
                    artifact_path=artifact_rel,
                    artifact_sha256=artifact_sha256,
                    metrics=metrics_json,
                    feature_names=feature_names,
                    threshold=threshold,
                    trained_at=trained_at,
                )
                session.add(row)
                session.flush()
                # API and worker can have a different UID from the registrar.
                staging_path.chmod(0o755)
                staging_path.rename(destination)
        except IntegrityError as exc:
            if destination.exists():
                rmtree(destination)
            raise ValueError(f"Could not register model version: {version}") from exc
        except Exception:
            if destination.exists():
                rmtree(destination)
            raise
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--family", choices=MODEL_FAMILIES, default=VN_DISTRESS)
    args = parser.parse_args()
    settings = get_settings()
    engine = create_database_engine(settings.database_url, pooled=False)
    try:
        row = register_model(engine, settings, args.model, args.metadata, model_family=args.family)
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        parser.exit(1, f"Model registration failed: {exc}\n")
    finally:
        engine.dispose()
    print(json.dumps({
        "id": row.id, "version": row.version, "model_family": row.model_family,
        "stage": row.stage, "artifact_path": row.artifact_path,
    }))


if __name__ == "__main__":
    main()
