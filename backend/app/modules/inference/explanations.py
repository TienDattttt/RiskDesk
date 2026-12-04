import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.sparse import issparse
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class FeatureExplainer:
    feature_names: tuple[str, ...]
    compute: Callable[[Any], np.ndarray]


def build_explainer(model: Any, feature_names: tuple[str, ...], positive_index: int) -> FeatureExplainer | None:
    estimator = model.steps[-1][1] if isinstance(model, Pipeline) else model
    if not isinstance(estimator, (HistGradientBoostingClassifier, LogisticRegression)):
        return None

    preprocessing = model[:-1] if isinstance(model, Pipeline) and len(model.steps) > 1 else None
    if preprocessing is not None:
        try:
            feature_names = tuple(preprocessing.get_feature_names_out(feature_names))
        except (AttributeError, NotImplementedError):
            logger.info("Feature contributions unavailable: preprocessing cannot name its output columns")
            return None

    orientation = 1 if positive_index == 1 else -1
    if isinstance(estimator, LogisticRegression):
        # Binary multinomial probabilities use softmax over opposing logits.
        scale = 2 if getattr(estimator, "multi_class", None) == "multinomial" else 1
        coefficients = orientation * scale * estimator.coef_[0]

        def explain(values):
            if issparse(values):
                return values.multiply(coefficients).toarray()
            return np.asarray(values) * coefficients
    else:
        from shap import TreeExplainer

        tree_explainer = TreeExplainer(estimator)

        def explain(values):
            return orientation * tree_explainer.shap_values(values)

    missing_indices = tuple(
        idx for idx, name in enumerate(feature_names) if name.startswith("missingindicator_")
    )

    def compute(frame):
        values = preprocessing.transform(frame) if preprocessing is not None else frame
        result = np.array(explain(values), dtype=float, copy=True)
        for idx in missing_indices:
            indicator = values[:, idx].toarray().ravel() if issparse(values) else np.asarray(values)[:, idx]
            result[indicator == 0, idx] = 0.0
        return result

    return FeatureExplainer(feature_names, compute)
