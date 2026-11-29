import logging

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.datastructures import State

from app.modules.inference.loader import LoadedModel, load_model
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import (
    ModelArtifactError, get_production_version, load_registered_model, production_version,
)


logger = logging.getLogger(__name__)


def cached_model(state: State, version: ModelVersion) -> LoadedModel:
    with state.model_lock:
        model = state.models.get(version.id)
        if model is None or (version.artifact_sha256 and model.artifact_sha256 != version.artifact_sha256):
            model = load_registered_model(version, state.settings)
            state.models[version.id] = model
        return model


def activate_model(state: State, version: ModelVersion | None) -> LoadedModel | None:
    if version is None:
        if state.bootstrap_model is None:
            try:
                state.bootstrap_model = load_model(state.settings.model_path)
            except (OSError, ValueError, RuntimeError, TypeError):
                logger.error("bootstrap_model_unavailable", exc_info=True)
        if state.active_model_version is not None or state.model is None:
            state.model = state.bootstrap_model
    else:
        try:
            state.model = cached_model(state, version)
        except ModelArtifactError:
            logger.error("production_model_unavailable version_id=%s", version.id, exc_info=True)
            state.model = None
    state.active_model_version = version.id if version is not None else None
    return state.model


def resolve_active_model(state: State, session: Session | None = None) -> tuple[LoadedModel | None, ModelVersion | None]:
    with state.model_lock:
        try:
            version = get_production_version(session) if session is not None else production_version(state.session_factory)
        except SQLAlchemyError:
            logger.warning("model_registry_unavailable", exc_info=True)
            return None, None
        return activate_model(state, version), version


def publish_model(state: State, version_id: int, model: LoadedModel) -> None:
    with state.model_lock:
        state.models[version_id] = model
        # Another process may already have committed a subsequent activation.
        resolve_active_model(state)
