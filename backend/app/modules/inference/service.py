import logging
from math import isclose

import numpy as np
import pandas as pd
from fastapi import HTTPException
from pydantic import ValidationError

from app.modules.inference.loader import LoadedModel
from app.modules.inference.schemas import FeatureContribution, ScoringRequest, ScoringResponse


logger = logging.getLogger(__name__)


class ScoringService:
    def __init__(self, model: LoadedModel) -> None:
        self.model = model

    def score_single(self, features: dict[str, float]) -> ScoringResponse:
        return self.score_batch([features])[0]

    def score_batch(self, features_list: list[dict[str, float]]) -> list[ScoringResponse]:
        if not features_list:
            raise HTTPException(status_code=400, detail="Batch must contain at least one sample")

        model = self.model
        context = {"feature_names": model.feature_names}
        samples = []
        for index, features in enumerate(features_list):
            try:
                sample = ScoringRequest.model_validate({"features": features}, context=context)
            except ValidationError as exc:
                errors = [
                    {"location": [index, *error["loc"]], "message": error["msg"], "type": error["type"]}
                    for error in exc.errors()
                ]
                raise HTTPException(status_code=422, detail=errors) from exc
            samples.append(sample.features)

        return self.score_prepared(samples)

    def score_prepared(self, samples: list[dict[str, float]]) -> list[ScoringResponse]:
        try:
            return self.score_samples(samples)
        except Exception as exc:
            logger.error("Inference failed for model version %s (%s)", self.model.model_version, type(exc).__name__)
            raise HTTPException(status_code=500, detail="Inference model failed to score the input") from exc

    def score_samples(self, samples: list[dict[str, float]]) -> list[ScoringResponse]:
        """Score prepared samples, allowing stored inputs the fitted model can impute."""
        model = self.model
        inputs = self._inputs(samples)
        scores = self._probabilities(inputs)
        return [
            ScoringResponse(
                score=float(score), prediction=1 if score >= model.threshold else 0,
                threshold_used=model.threshold, model_version=model.model_version, feature_contributions=contributions,
            )
            for score, contributions in zip(scores, self._contributions(inputs), strict=True)
        ]

    def reproduce_contributions(self, stored_score: float, features: dict[str, float]) -> list[FeatureContribution]:
        if self.model.explainer is None or not set(features).intersection(self.model.feature_names):
            return []
        # The universe import supplies NaN for absent inputs, which the fitted pipeline handles.
        inputs = self._inputs([features])
        try:
            reproduced = self._probabilities(inputs)[0]
        except Exception:
            logger.info("Stored inputs could not be scored by model %s", self.model.model_version, exc_info=True)
            return []
        if not isclose(reproduced, stored_score, rel_tol=1e-8, abs_tol=1e-12):
            return []
        return self._contributions(inputs)[0] or []

    def validate_prediction(self) -> None:
        sample = dict.fromkeys(self.model.feature_names, 1.0)
        self._probabilities(self._inputs([sample]))

    def _inputs(self, samples: list[dict[str, float]]) -> pd.DataFrame | np.ndarray:
        frame = pd.DataFrame(samples, columns=list(self.model.feature_names), dtype=float)
        return frame if self.model.use_named_columns else frame.to_numpy()

    def _probabilities(self, inputs: pd.DataFrame | np.ndarray) -> np.ndarray:
        values = np.asarray(self.model.model.predict_proba(inputs), dtype=float)
        if values.shape != (len(inputs), 2):
            raise ValueError(f"Unexpected predict_proba shape: {values.shape}")
        scores = values[:, self.model.positive_class_index]
        if not np.isfinite(scores).all() or ((scores < 0) | (scores > 1)).any():
            raise ValueError("predict_proba returned an invalid class 1 probability")
        return scores

    def _contributions(self, inputs: pd.DataFrame | np.ndarray) -> list[list[FeatureContribution] | None]:
        explainer = self.model.explainer
        if explainer is None:
            return [None] * len(inputs)
        try:
            values = explainer.compute(inputs)
            if values.shape != (len(inputs), len(explainer.feature_names)) or not np.isfinite(values).all():
                raise ValueError("Invalid feature contributions returned by the model explainer")
        except Exception:
            logger.warning("Feature contributions failed for model version %s", self.model.model_version, exc_info=True)
            return [None] * len(inputs)
        return [
            [
                FeatureContribution(feature=name, contribution=float(value))
                for name, value in zip(explainer.feature_names, row, strict=True)
                if not (name.startswith("missingindicator_") and value == 0)
            ]
            for row in values
        ]
