import hashlib
import json
import logging
from collections.abc import Mapping, Set
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib

from app.modules.inference.explanations import FeatureExplainer, build_explainer


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LoadedModel:
    model: Any
    feature_names: tuple[str, ...]
    threshold: float
    model_version: str
    loaded_at: datetime
    positive_class_index: int
    use_named_columns: bool
    explainer: FeatureExplainer | None
    artifact_sha256: str
    target_definition: str | None = None


def _read_metadata(path: Path) -> dict:
    for metadata_path in (path.with_suffix(".metadata.json"), path.with_name("metadata.json")):
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            raise ValueError(f"Cannot read inference model metadata at {metadata_path}: {exc}") from exc
        if not isinstance(metadata, dict):
            raise ValueError(f"Inference model metadata at {metadata_path} must be a JSON object")
        return metadata
    return {}


def _resolve_feature_names(path: Path, n_features: int | None, **sources: Any) -> tuple[str, ...]:
    names = ()
    for source, value in sources.items():
        if value is None:
            continue
        try:
            candidate = tuple(value) if not isinstance(value, (str, Mapping, Set)) else ()
        except TypeError:
            candidate = ()
        if (not candidate or any(not isinstance(name, str) or not name for name in candidate)
                or len(set(candidate)) != len(candidate)):
            raise ValueError(f"Invalid feature names in {source} for inference model at {path}")
        if names and candidate != names:
            raise ValueError(f"Feature mismatch for inference model at {path}: {source} lists "
                             f"{candidate}, expected {names} in training order")
        names = candidate
    if not names:
        raise ValueError(f"No ordered feature names found for inference model at {path}")
    if n_features is not None and n_features != len(names):
        raise ValueError(f"Feature mismatch for inference model at {path}: model expects "
                         f"{n_features} columns, contract lists {len(names)}")
    return names


def load_model(
    path: Path, *, registered_version: str | None = None, expected_sha256: str | None = None,
) -> LoadedModel:
    """Load a trusted sklearn classifier or a bundle containing its fitted pipeline."""
    try:
        artifact = path.open("rb")
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Inference model file does not exist: {path}. Check MODEL_PATH.") from exc

    with artifact:
        digest = hashlib.file_digest(artifact, "sha256").hexdigest()
        if expected_sha256 is not None and digest != expected_sha256:
            raise ValueError(f"Artifact checksum differs from the promoted registry entry at {path}")
        artifact.seek(0)
        try:
            payload = joblib.load(artifact)
        except Exception as exc:
            raise RuntimeError(f"Cannot deserialize inference model at {path}: {exc}") from exc

        bundle = payload if isinstance(payload, dict) else {}
        model = bundle.get("pipeline") if isinstance(payload, dict) else payload
        if not callable(getattr(model, "predict_proba", None)):
            raise TypeError(f"Inference model at {path} must expose predict_proba() for financial ratios")
        classes = list(getattr(model, "classes_", ()))
        if len(classes) != 2 or set(classes) != {0, 1}:
            raise ValueError(f"Inference model at {path} must be fitted with binary classes 0 and 1")

        metadata = _read_metadata(path)
        fitted_names = getattr(model, "feature_names_in_", None)
        names = _resolve_feature_names(
            path, getattr(model, "n_features_in_", None),
            fitted_model=fitted_names, bundle=bundle.get("feature_names"),
            metadata=metadata.get("feature_names"),
        )
        thresholds = [value for value in (
            bundle.get("threshold"), getattr(model, "threshold", None), metadata.get("threshold"),
        ) if value is not None]
        if not thresholds or any(
            isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1
            for value in thresholds
        ):
            raise ValueError(f"Inference model at {path} requires a validation threshold between 0 and 1")
        threshold = float(thresholds[0])
        if any(value != threshold for value in thresholds[1:]):
            raise ValueError(f"Threshold mismatch between inference model and metadata at {path}")

        declared_versions = [
            value for value in (metadata.get("model_version"), bundle.get("model_version"),
                                getattr(model, "model_version", None)) if value is not None
        ]
        version = declared_versions[0] if declared_versions else registered_version or f"sha256:{digest[:12]}"
        if not isinstance(version, str) or not version.strip():
            raise ValueError(f"Invalid model_version for inference model at {path}")
        if registered_version is not None and any(value != registered_version for value in declared_versions):
            raise ValueError(f"Version mismatch between registry and inference artifact at {path}")

    target_definition = bundle.get("target_definition")
    positive_index = classes.index(1)
    try:
        explainer = build_explainer(model, names, positive_index)
    except Exception:
        logger.warning("Cannot initialize feature contributions for model version %s", version, exc_info=True)
        explainer = None

    loaded = LoadedModel(
        model=model, feature_names=names, threshold=threshold, model_version=version,
        loaded_at=datetime.now(UTC), positive_class_index=positive_index,
        use_named_columns=fitted_names is not None,
        explainer=explainer,
        artifact_sha256=digest,
        target_definition=target_definition if isinstance(target_definition, str) else None,
    )
    logger.info("inference_model_loaded version=%s features=%d threshold=%s", version, len(names), threshold)
    return loaded
