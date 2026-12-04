import logging
from collections import OrderedDict
from collections.abc import MutableMapping

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.datastructures import State

from app.modules.bankruptcy.service import BankruptcyRelease, load_release
from app.modules.inference.loader import LoadedModel, load_bootstrap_model
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import (
    US_BANKRUPTCY,
    VN_DISTRESS,
    ModelArtifactError,
    get_production_version,
    load_registered_bankruptcy_release,
    load_registered_model,
    production_version,
)


logger = logging.getLogger(__name__)
MAX_CACHED_MODELS = 8


def _lru_get(cache: MutableMapping[int, object], key: int, expected_sha256: str | None) -> object | None:
    item = cache.get(key)
    if item is None:
        return None
    digest = getattr(item, "artifact_sha256", None) or getattr(item, "digest", None)
    if digest != expected_sha256:
        cache.pop(key, None)
        return None
    cache[key] = cache.pop(key)
    return item


def _lru_put(cache: MutableMapping[int, object], key: int, value: object) -> None:
    cache.pop(key, None)
    cache[key] = value
    while len(cache) > MAX_CACHED_MODELS:
        oldest = next(iter(cache))
        cache.pop(oldest, None)


def cached_model(state: State, version: ModelVersion) -> LoadedModel:
    with state.model_lock:
        cached = _lru_get(state.models, version.id, version.artifact_sha256)
    if cached is not None:
        return cached  # type: ignore[return-value]
    model = load_registered_model(version, state.settings)
    with state.model_lock:
        _lru_put(state.models, version.id, model)
        return model


def _bankruptcy_cache(state: State) -> MutableMapping[int, object]:
    cache = getattr(state, "bankruptcy_models", None)
    if cache is None:
        cache = OrderedDict()
        state.bankruptcy_models = cache
    return cache


def cached_bankruptcy_model(state: State, version: ModelVersion) -> BankruptcyRelease:
    with state.model_lock:
        cache = _bankruptcy_cache(state)
        cached = _lru_get(cache, version.id, version.artifact_sha256)
    if cached is not None:
        return cached  # type: ignore[return-value]
    release = load_registered_bankruptcy_release(version, state.settings)
    with state.model_lock:
        cache = _bankruptcy_cache(state)
        _lru_put(cache, version.id, release)
        return release


def activate_model(state: State, version: ModelVersion | None) -> LoadedModel | None:
    if version is None:
        with state.model_lock:
            bootstrap = state.bootstrap_model
        if bootstrap is None:
            try:
                bootstrap = load_bootstrap_model(state.settings.model_path)
            except (OSError, ValueError, RuntimeError, TypeError):
                logger.error("bootstrap_model_unavailable", exc_info=True)
                bootstrap = None
        with state.model_lock:
            if bootstrap is not None and state.bootstrap_model is None:
                state.bootstrap_model = bootstrap
            if state.active_model_version is not None or state.model is None:
                state.model = state.bootstrap_model
            state.active_model_version = None
            return state.model

    try:
        loaded = cached_model(state, version)
    except ModelArtifactError:
        logger.error("production_model_unavailable version_id=%s", version.id, exc_info=True)
        loaded = None
    with state.model_lock:
        state.model = loaded
        state.active_model_version = version.id
        return state.model


def activate_bankruptcy_model(state: State, version: ModelVersion | None) -> BankruptcyRelease | None:
    if version is None:
        with state.model_lock:
            bootstrap = getattr(state, "bootstrap_bankruptcy_model", None)
        if bootstrap is None:
            try:
                bootstrap = load_release(state.settings.bankruptcy_release_path)
            except Exception:
                logger.warning("bankruptcy_release_unavailable", exc_info=True)
                bootstrap = None
        with state.model_lock:
            if bootstrap is not None and getattr(state, "bootstrap_bankruptcy_model", None) is None:
                state.bootstrap_bankruptcy_model = bootstrap
            if getattr(state, "active_bankruptcy_version", None) is not None or getattr(state, "bankruptcy_model", None) is None:
                state.bankruptcy_model = getattr(state, "bootstrap_bankruptcy_model", None)
            state.active_bankruptcy_version = None
            return state.bankruptcy_model

    try:
        loaded = cached_bankruptcy_model(state, version)
    except ModelArtifactError:
        logger.error("bankruptcy_production_model_unavailable version_id=%s", version.id, exc_info=True)
        loaded = None
    with state.model_lock:
        state.bankruptcy_model = loaded
        state.active_bankruptcy_version = version.id
        return state.bankruptcy_model


def resolve_active_model(state: State, session: Session | None = None) -> tuple[LoadedModel | None, ModelVersion | None]:
    try:
        version = (
            get_production_version(session, family=VN_DISTRESS)
            if session is not None
            else production_version(state.session_factory, family=VN_DISTRESS)
        )
    except SQLAlchemyError:
        logger.warning("model_registry_unavailable", exc_info=True)
        return None, None
    return activate_model(state, version), version


def resolve_active_bankruptcy_model(
    state: State, session: Session | None = None,
) -> tuple[BankruptcyRelease | None, ModelVersion | None]:
    try:
        version = (
            get_production_version(session, family=US_BANKRUPTCY)
            if session is not None
            else production_version(state.session_factory, family=US_BANKRUPTCY)
        )
    except SQLAlchemyError:
        logger.warning("bankruptcy_model_registry_unavailable", exc_info=True)
        return None, None
    return activate_bankruptcy_model(state, version), version


def active_production_version_name(state: State, session: Session | None = None) -> str | None:
    model, version = resolve_active_model(state, session)
    if version is not None:
        return version.version
    if model is not None:
        return model.model_version
    return None


def publish_model(state: State, version_id: int, model: LoadedModel) -> None:
    with state.model_lock:
        _lru_put(state.models, version_id, model)
    # Query outside model_lock: another process may already have committed a subsequent activation.
    resolve_active_model(state)


def publish_bankruptcy_model(state: State, version_id: int, release: BankruptcyRelease) -> None:
    with state.model_lock:
        cache = _bankruptcy_cache(state)
        _lru_put(cache, version_id, release)
    resolve_active_bankruptcy_model(state)
