import json
from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.deps import DBSession, get_current_user, require_role
from app.modules.audit.middleware import audit_action
from app.modules.inference.loader import LoadedModel
from app.modules.inference.schemas import (
    CompanyModelInfoResponse,
    CompanyRatioScoringRequest,
    CompanyScoringResponse,
    ModelInfoResponse,
    ScoringRequest,
    ScoringResponse,
    ScoringValidationResponse,
    StatementScoringRequest,
    StatementScoringResponse,
)
from app.modules.inference.service import ScoringService
from app.modules.inference.statements import score_company_ratios, score_statements, supports_statements
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import ModelArtifactError
from app.modules.model_versions.runtime import cached_model, resolve_active_model
from app.modules.watchlist.schemas import MAX_SQL_ID


router = APIRouter(prefix="/api/v1/inference", tags=["inference"])
analysts_only = [Depends(require_role("admin", "analyst"))]
authenticated = [Depends(get_current_user)]
validation_response = {422: {"model": ScoringValidationResponse, "description": "Invalid scoring input"}}
company_responses = {**validation_response, 409: {"description": "Incompatible model"}}


def get_model(request: Request, session: DBSession) -> LoadedModel:
    model, _ = resolve_active_model(request.app.state, session)
    if model is None:
        raise HTTPException(status_code=503, detail="Inference model is unavailable")
    return model


ModelDependency = Annotated[LoadedModel, Depends(get_model)]
VersionId = Annotated[int | None, Query(ge=1, le=MAX_SQL_ID)]


def get_prediction_model(request: Request, session: DBSession, model_version_id: VersionId = None) -> LoadedModel:
    if model_version_id is None:
        return get_model(request, session)
    version = session.get(ModelVersion, model_version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Model version not found")
    try:
        return cached_model(request.app.state, version)
    except ModelArtifactError:
        raise HTTPException(status_code=503, detail="Inference model is unavailable") from None


PredictionModel = Annotated[LoadedModel, Depends(get_prediction_model)]


@router.post("/predict", dependencies=analysts_only, responses=validation_response)
@audit_action("predict")
def predict(request: ScoringRequest, model: PredictionModel) -> ScoringResponse:
    return ScoringService(model).score_single(request.features)


@router.post("/predict/batch", dependencies=analysts_only, responses={**validation_response, 400: {"description": "Batch is empty"}})
@audit_action("predict")
def predict_batch(requests: list[ScoringRequest], model: PredictionModel) -> list[ScoringResponse]:
    return ScoringService(model).score_batch([request.features for request in requests])


@router.post("/predict/statements", dependencies=authenticated, responses=company_responses)
@audit_action("predict")
def predict_statements(request: StatementScoringRequest, model: ModelDependency) -> StatementScoringResponse:
    return score_statements(request, model)


@router.post("/predict/company-ratios", dependencies=authenticated, responses=company_responses)
@audit_action("predict")
def predict_company_ratios(request: CompanyRatioScoringRequest, model: ModelDependency) -> CompanyScoringResponse:
    return score_company_ratios(request, model)


@router.get("/company/model-info", dependencies=authenticated)
def company_model_info(model: ModelDependency) -> CompanyModelInfoResponse:
    return CompanyModelInfoResponse(
        model_version=model.model_version, feature_names=model.feature_names,
        statement_input_supported=supports_statements(model),
    )


@router.get("/model-info", dependencies=analysts_only)
def model_info(request: Request, session: DBSession) -> ModelInfoResponse:
    model, version = resolve_active_model(request.app.state, session)
    if model is None:
        raise HTTPException(status_code=503, detail="Inference model is unavailable")
    return ModelInfoResponse(
        model_version=model.model_version, feature_names=model.feature_names,
        threshold=model.threshold, loaded_at=model.loaded_at,
        trained_at=version.trained_at.replace(tzinfo=UTC) if version is not None else None,
        metrics=json.loads(version.metrics) if version is not None else {},
        statement_input_supported=supports_statements(model),
    )
