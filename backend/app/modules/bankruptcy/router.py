import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import ValidationError

from app.api.deps import CurrentUser, DBSession, require_role
from app.core.rate_limit import enforce_rate_limit, rate_limit_key
from app.modules.audit.middleware import audit_action
from app.modules.bankruptcy.schemas import (
    BankruptcyAssessmentDetail,
    BankruptcyAssessmentPage,
    BankruptcyBatchItemResult,
    BankruptcyBatchRequest,
    BankruptcyBatchResponse,
    BankruptcyInfo,
    BankruptcyRequest,
    BankruptcyResult,
)
from app.modules.bankruptcy.service import (
    BankruptcyRelease,
    assessment_detail,
    build_model_info,
    delete_assessment,
    get_assessment,
    list_assessments,
    predict,
    save_assessment,
)
from app.modules.model_versions.registry import ModelArtifactError
from app.modules.model_versions.runtime import resolve_active_bankruptcy_model
from app.modules.watchlist.schemas import MAX_SQL_ID


logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/v1/bankruptcy",
    tags=["bankruptcy"],
    dependencies=[Depends(require_role("viewer", "analyst", "admin"))],
)
AssessmentId = Annotated[int, Path(ge=1, le=MAX_SQL_ID)]


def _enforce_bankruptcy_limit(bucket: str, limit: int, window_seconds: int):
    def enforce(request: Request, user: CurrentUser) -> None:
        enforce_rate_limit(request.app.state.redis, rate_limit_key(bucket, str(user.id)), limit, window_seconds)

    return enforce


single_rate_limit = [Depends(_enforce_bankruptcy_limit("bankruptcy-single", 60, 60))]
batch_rate_limit = [Depends(require_role("analyst", "admin")), Depends(_enforce_bankruptcy_limit("bankruptcy-batch", 10, 60))]


def get_release(request: Request, session: DBSession) -> BankruptcyRelease:
    release, _ = resolve_active_bankruptcy_model(request.app.state, session)
    if release is None:
        raise HTTPException(503, "Mô hình phá sản chưa sẵn sàng. Các chức năng khác vẫn sử dụng được.")
    return release


ActiveRelease = Annotated[BankruptcyRelease, Depends(get_release)]


def _validation_message(exc: ValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "Dữ liệu hồ sơ không hợp lệ."
    first = errors[0]
    message = str(first.get("msg") or "Dữ liệu hồ sơ không hợp lệ.")
    if message.startswith("Value error, "):
        message = message[len("Value error, "):]
    return message


@router.get("/model-info", response_model=BankruptcyInfo)
def model_info(release: ActiveRelease) -> BankruptcyInfo:
    try:
        return build_model_info(release)
    except (ModelArtifactError, FileNotFoundError, RuntimeError):
        logger.exception("bankruptcy_model_info_failed")
        raise HTTPException(503, "Không thể đọc thông tin mô hình phá sản.") from None


@router.post("/predict", response_model=BankruptcyResult, dependencies=single_rate_limit)
@audit_action("bankruptcy.predict")
def predict_company(
    payload: BankruptcyRequest,
    release: ActiveRelease,
    session: DBSession,
    user: CurrentUser,
) -> BankruptcyResult:
    try:
        result = predict(release, payload)
        if payload.save_history:
            saved = save_assessment(session, user, payload, result)
            session.commit()
            result.assessment_id = saved.id
        return result
    except (ModelArtifactError, FileNotFoundError, RuntimeError):
        session.rollback()
        logger.exception("bankruptcy_predict_failed user_id=%s", user.id)
        raise HTTPException(503, "Không thể chấm điểm hồ sơ. Vui lòng thử lại.") from None


@router.post("/predict/batch", response_model=BankruptcyBatchResponse, dependencies=batch_rate_limit)
@audit_action("bankruptcy.predict_batch")
def predict_batch(
    payload: BankruptcyBatchRequest,
    release: ActiveRelease,
    session: DBSession,
    user: CurrentUser,
) -> BankruptcyBatchResponse:
    items: list[BankruptcyBatchItemResult] = []
    saved_records = []
    try:
        for row in payload.rows:
            candidate = {
                "display_name": row.display_name,
                "report_year": row.report_year,
                "market": row.market,
                "input_unit": row.input_unit,
                "features": row.features,
                "save_history": payload.save_history,
            }
            try:
                validated = BankruptcyRequest.model_validate(candidate)
            except ValidationError as exc:
                items.append(BankruptcyBatchItemResult(
                    row_id=row.row_id,
                    display_name=row.display_name.strip(),
                    status="error",
                    error=_validation_message(exc),
                ))
                continue
            result = predict(release, validated)
            if payload.save_history:
                saved = save_assessment(session, user, validated, result)
                saved_records.append((result, saved))
            items.append(BankruptcyBatchItemResult(
                row_id=row.row_id,
                display_name=validated.display_name,
                status="ok",
                result=result,
            ))
        if saved_records:
            session.commit()
            for result, saved in saved_records:
                result.assessment_id = saved.id
    except (ModelArtifactError, FileNotFoundError, RuntimeError):
        session.rollback()
        logger.exception("bankruptcy_predict_batch_failed user_id=%s", user.id)
        raise HTTPException(503, "Không thể chấm điểm lô hồ sơ. Vui lòng thử lại.") from None

    succeeded = sum(1 for item in items if item.status == "ok")
    return BankruptcyBatchResponse(
        total=len(items),
        succeeded=succeeded,
        failed=len(items) - succeeded,
        items=items,
    )


@router.get("/assessments", response_model=BankruptcyAssessmentPage)
@audit_action("bankruptcy.list_assessments", failures_only=True)
def assessments_list(
    session: DBSession,
    user: CurrentUser,
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> BankruptcyAssessmentPage:
    return list_assessments(session, user, page=page, page_size=page_size)


@router.get("/assessments/{assessment_id}", response_model=BankruptcyAssessmentDetail)
@audit_action("bankruptcy.get_assessment", failures_only=True)
def assessment_get(assessment_id: AssessmentId, session: DBSession, user: CurrentUser) -> BankruptcyAssessmentDetail:
    return assessment_detail(get_assessment(session, user, assessment_id))


@router.delete("/assessments/{assessment_id}", status_code=status.HTTP_204_NO_CONTENT)
@audit_action("bankruptcy.delete_assessment")
def assessment_delete(assessment_id: AssessmentId, session: DBSession, user: CurrentUser) -> None:
    delete_assessment(session, user, assessment_id)
