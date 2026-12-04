import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.modules.bankruptcy.service import BankruptcyRelease, load_release
from app.modules.inference.loader import LoadedModel, is_model_sha256, load_model
from app.modules.inference.service import ScoringService
from app.modules.model_versions.models import ModelVersion


PRODUCTION = "production"
STAGING = "staging"
ARCHIVED = "archived"
VN_DISTRESS = "vn_distress"
US_BANKRUPTCY = "us_bankruptcy"
MODEL_FAMILIES = (VN_DISTRESS, US_BANKRUPTCY)


class ModelArtifactError(ValueError):
    pass


def get_production_version(session: Session, family: str = VN_DISTRESS) -> ModelVersion | None:
    return session.scalar(
        select(ModelVersion)
        .where(ModelVersion.model_family == family, ModelVersion.stage == PRODUCTION)
        .order_by(ModelVersion.promoted_at.desc(), ModelVersion.id.desc())
        .limit(1)
    )


def production_version(session_factory: sessionmaker[Session], family: str = VN_DISTRESS) -> ModelVersion | None:
    with session_factory() as session:
        return get_production_version(session, family=family)


def artifact_root(settings: Settings) -> Path:
    return (settings.model_artifacts_dir or settings.model_path.parent).resolve()


def load_registered_model(version: ModelVersion, settings: Settings) -> LoadedModel:
    if version.model_family != VN_DISTRESS:
        raise ModelArtifactError(f"Expected model_family {VN_DISTRESS!r}, got {version.model_family!r}")
    expected_sha256 = version.artifact_sha256
    if not is_model_sha256(expected_sha256):
        raise ModelArtifactError("Registered model artifact requires a valid SHA-256")
    try:
        root = artifact_root(settings)
        path = (root / Path(version.artifact_path)).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Model artifact must be a file under the configured model artifacts directory")
        model = load_model(path, registered_version=version.version, expected_sha256=expected_sha256)
        if json.loads(version.feature_names) != list(model.feature_names) or model.threshold != version.threshold:
            raise ValueError("Model features or threshold differ from the registered contract")
        ScoringService(model).validate_prediction()
    except Exception as exc:
        raise ModelArtifactError("Cannot load or score with the registered model artifact") from exc
    return model


def load_registered_bankruptcy_release(version: ModelVersion, settings: Settings) -> BankruptcyRelease:
    if version.model_family != US_BANKRUPTCY:
        raise ModelArtifactError(f"Expected model_family {US_BANKRUPTCY!r}, got {version.model_family!r}")
    expected_sha256 = version.artifact_sha256
    if not is_model_sha256(expected_sha256):
        raise ModelArtifactError("Registered bankruptcy artifact requires a valid SHA-256")
    try:
        root = artifact_root(settings)
        path = (root / Path(version.artifact_path)).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Bankruptcy artifact must be a file under the configured model artifacts directory")
        release = load_release(path.parent)
        if release.digest != expected_sha256:
            raise ValueError("Bankruptcy artifact digest differs from registered SHA-256")
        if release.metadata.get("model_version") != version.version:
            raise ValueError("Bankruptcy model_version differs from registry entry")
        if float(release.metadata["threshold"]) != version.threshold:
            raise ValueError("Bankruptcy threshold differs from registry entry")
        feature_keys = [item["key"] for item in release.contract["features"]]
        if json.loads(version.feature_names) != feature_keys:
            raise ValueError("Bankruptcy feature names differ from registry entry")
    except Exception as exc:
        raise ModelArtifactError("Cannot load or score with the registered bankruptcy artifact") from exc
    return release
