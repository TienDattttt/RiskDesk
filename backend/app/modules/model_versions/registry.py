import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.modules.inference.loader import LoadedModel, load_model
from app.modules.inference.service import ScoringService
from app.modules.model_versions.models import ModelVersion


PRODUCTION = "production"
STAGING = "staging"
ARCHIVED = "archived"


class ModelArtifactError(ValueError):
    pass


def get_production_version(session: Session) -> ModelVersion | None:
    return session.scalar(
        select(ModelVersion).where(ModelVersion.stage == PRODUCTION)
        .order_by(ModelVersion.promoted_at.desc(), ModelVersion.id.desc()).limit(1)
    )


def production_version(session_factory: sessionmaker[Session]) -> ModelVersion | None:
    with session_factory() as session:
        return get_production_version(session)


def artifact_root(settings: Settings) -> Path:
    return (settings.model_artifacts_dir or settings.model_path.parent).resolve()


def load_registered_model(version: ModelVersion, settings: Settings) -> LoadedModel:
    try:
        root = artifact_root(settings)
        path = (root / Path(version.artifact_path)).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Model artifact must be a file under the configured model artifacts directory")
        model = load_model(path, registered_version=version.version, expected_sha256=version.artifact_sha256)
        if json.loads(version.feature_names) != list(model.feature_names) or model.threshold != version.threshold:
            raise ValueError("Model features or threshold differ from the registered contract")
        ScoringService(model).validate_prediction()
    except Exception as exc:
        raise ModelArtifactError("Cannot load or score with the registered model artifact") from exc
    return model
