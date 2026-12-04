import json
import logging
from collections.abc import Iterator
from math import isfinite
from uuid import uuid4

from celery import Task
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session
from threadpoolctl import threadpool_limits

from app.core.config import Settings, get_settings
from app.db.base import utc_timestamp
from app.db.session import acquire_transaction_lock, create_database_engine
from app.modules.alerts.evaluator import evaluate_alert_rules
from app.modules.audit.models import AuditLog
from app.modules.companies.models import FinancialFeature
from app.modules.inference.loader import LoadedModel
from app.modules.inference.schemas import ScoringResponse
from app.modules.inference.service import ScoringService
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import (
    PRODUCTION,
    VN_DISTRESS,
    ModelArtifactError,
    get_production_version,
    load_registered_model,
)
from app.modules.portfolio.service import CACHE_GENERATION_KEY
from app.modules.scores.models import Score, ScoreRevision
from app.workers.celery_app import RUN_BATCH_SCORING, celery_app


logger = logging.getLogger(__name__)
BATCH_SIZE = 256
SCORE_CHANGE_TOLERANCE = 1e-12


class BatchLockUnavailable(RuntimeError):
    pass


def _parse_feature_payload(raw: str) -> dict:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Expected a feature object")
    return data


def _entity_type(data: dict) -> str | None:
    reported = data.get("reported_financials")
    if isinstance(reported, dict):
        value = reported.get("entity_type")
        if isinstance(value, str):
            return value
    return None


def _current_interest_shortfall(data: dict) -> bool | None:
    reported = data.get("reported_financials")
    if not isinstance(reported, dict):
        return None
    ebit = reported.get("ebit")
    interest = reported.get("interest_expense")
    if type(ebit) not in (int, float) or type(interest) not in (int, float):
        return None
    if not (isfinite(ebit) and isfinite(interest)):
        return None
    normalized_interest = -float(interest) if interest <= 0 else float(interest)
    return float(ebit) < normalized_interest


def _stored_features(data: dict, names: tuple[str, ...]) -> dict[str, float]:
    sample = {}
    for name in names:
        value = data.get(name)
        if value is None:
            continue
        if type(value) not in (int, float) or not isfinite(value):
            raise ValueError(f"Invalid numeric input for {name}")
        sample[name] = float(value)
    if not sample:
        raise ValueError("No model features available")
    return sample


def _score_chunk(
    service: ScoringService, samples: list[tuple[int, dict[str, float]]], context: dict,
) -> Iterator[tuple[int, ScoringResponse | None]]:
    try:
        results = service.score_samples([features for _, features in samples])
    except ValueError:
        # An individual row may require imputation that the selected model cannot perform.
        for company_id, features in samples:
            try:
                prediction = service.score_samples([features])[0]
            except ValueError:
                logger.warning("batch_company_inference_failed", extra={"job": context | {"company_id": company_id}})
                prediction = None
            yield company_id, prediction
    else:
        for (company_id, _), prediction in zip(samples, results, strict=True):
            yield company_id, prediction


def _score_unchanged(
    row: Score,
    result: ScoringResponse,
    run_purpose: str,
    shortfall: bool | None,
    breakdown: str | None = None,
) -> bool:
    if row.breakdown is None and breakdown is not None:
        return False
    return (
        abs(row.score - result.score) <= SCORE_CHANGE_TOLERANCE
        and bool(row.prediction) == bool(result.prediction)
        and abs(row.threshold - result.threshold_used) <= SCORE_CHANGE_TOLERANCE
        and row.run_purpose == run_purpose
        and row.current_interest_shortfall == shortfall
    )


def _score_universe(
    session: Session,
    service: ScoringService,
    year: int,
    overwrite: bool,
    run_purpose: str,
    summary: dict,
) -> None:
    version = service.model.model_version
    existing = {row.company_id: row for row in session.scalars(select(Score).where(
        Score.fiscal_year == year, Score.model_version == version,
    ))}
    rows = session.execute(select(FinancialFeature.company_id, FinancialFeature.feature_data).where(
        FinancialFeature.fiscal_year == year,
    ).order_by(FinancialFeature.company_id)).all()
    summary["total_companies"] = len(rows)
    context = {"task_id": summary["task_id"], "year": year, "model_version": version}

    with threadpool_limits(limits=1):
        for start in range(0, len(rows), BATCH_SIZE):
            samples: list[tuple[int, dict[str, float]]] = []
            shortfalls: dict[int, bool | None] = {}
            for company_id, raw in rows[start:start + BATCH_SIZE]:
                try:
                    data = _parse_feature_payload(raw)
                except (ValueError, OverflowError):
                    summary["errors"] += 1
                    logger.warning("batch_company_features_invalid", extra={"job": context | {"company_id": company_id}})
                    continue
                entity_type = _entity_type(data)
                if entity_type is not None and entity_type != "non_financial":
                    summary["ineligible_entity"] += 1
                    continue
                existing_row = existing.get(company_id)
                if existing_row is not None:
                    if run_purpose == "shadow" and existing_row.run_purpose == "production":
                        summary["skipped"] += 1
                        continue
                    if not overwrite and not (run_purpose == "production" and existing_row.run_purpose == "shadow"):
                        summary["skipped"] += 1
                        continue
                try:
                    features = _stored_features(data, service.model.feature_names)
                except (ValueError, OverflowError):
                    summary["errors"] += 1
                    logger.warning("batch_company_features_invalid", extra={"job": context | {"company_id": company_id}})
                    continue
                shortfalls[company_id] = _current_interest_shortfall(data)
                samples.append((company_id, features))
            if not samples:
                continue
            for company_id, result in _score_chunk(service, samples, context):
                if result is None:
                    summary["errors"] += 1
                    continue
                shortfall = shortfalls[company_id]
                breakdown = (
                    json.dumps([item.model_dump() for item in result.feature_contributions])
                    if result.feature_contributions is not None else None
                )
                row = existing.get(company_id)
                if row is not None:
                    if _score_unchanged(row, result, run_purpose, shortfall, breakdown):
                        summary["skipped"] += 1
                        continue
                    session.add(ScoreRevision(
                        company_id=row.company_id,
                        fiscal_year=row.fiscal_year,
                        model_version=row.model_version,
                        run_purpose=row.run_purpose,
                        score=row.score,
                        prediction=row.prediction,
                        threshold=row.threshold,
                        current_interest_shortfall=row.current_interest_shortfall,
                        breakdown=row.breakdown,
                        scored_at=row.scored_at,
                        batch_id=summary["task_id"],
                    ))
                    row.run_purpose = run_purpose
                    row.current_interest_shortfall = shortfall
                    row.score = result.score
                    row.prediction = bool(result.prediction)
                    row.threshold = result.threshold_used
                    row.breakdown = breakdown
                    row.scored_at = utc_timestamp()
                else:
                    row = Score(
                        company_id=company_id,
                        fiscal_year=year,
                        model_version=version,
                        run_purpose=run_purpose,
                        current_interest_shortfall=shortfall,
                        score=result.score,
                        prediction=bool(result.prediction),
                        threshold=result.threshold_used,
                        breakdown=breakdown,
                    )
                    session.add(row)
                summary["scored"] += 1


def _audit(summary: dict, user_id: int | None, request_id: str | None) -> AuditLog:
    return AuditLog(
        user_id=user_id, action="batch_scoring", entity_type="job", entity_id=summary["task_id"],
        request_id=request_id, payload=json.dumps(summary),
    )


def _completed_batch(session: Session, task_id: str) -> dict | None:
    payload = session.scalar(select(AuditLog.payload).where(
        AuditLog.action == "batch_scoring", AuditLog.entity_id == task_id,
        func.json_value(AuditLog.payload, "$.status") == "success",
    ).order_by(AuditLog.id.desc()).limit(1))
    return json.loads(payload) if payload is not None else None


def _resolve_version(session: Session, model_version_id: int | None) -> ModelVersion | None:
    return (
        session.get(ModelVersion, model_version_id, populate_existing=True)
        if model_version_id is not None
        else get_production_version(session, family=VN_DISTRESS)
    )


def _prepare_model(
    engine: Engine, settings: Settings, summary: dict,
) -> tuple[int, str, LoadedModel] | None:
    with Session(engine) as read_session:
        if _completed_batch(read_session, summary["task_id"]) is not None:
            return None
        year = summary["year"]
        if year is None:
            year = read_session.scalar(select(func.max(FinancialFeature.fiscal_year)))
        if year is None:
            return None
        version = _resolve_version(read_session, summary["model_version_id"])
        if version is None:
            return None
        if version.model_family != VN_DISTRESS:
            raise ValueError("Batch scoring only supports vn_distress model versions")
        read_session.expunge(version)
    return version.id, version.artifact_sha256, load_registered_model(version, settings)


def _safe_error_code(exc: Exception) -> str:
    if isinstance(exc, BatchLockUnavailable):
        return "batch_lock_unavailable"
    if isinstance(exc, ModelArtifactError):
        return "model_artifact_error"
    if isinstance(exc, DBAPIError):
        return "database_error"
    if isinstance(exc, SQLAlchemyError):
        return "sqlalchemy_error"
    if isinstance(exc, ValueError):
        return "invalid_batch_configuration"
    if isinstance(exc, RuntimeError):
        return "model_stage_conflict"
    return "batch_scoring_failed"


def _run_batch(
    session: Session,
    settings: Settings,
    summary: dict,
    user_id: int | None,
    request_id: str | None,
    *,
    prepared_model: tuple[int, str, LoadedModel] | None = None,
) -> dict:
    task_id = summary["task_id"]
    if (completed := _completed_batch(session, task_id)) is not None:
        return completed
    # Serialize writes with other batches and with the financial universe importer.
    if not acquire_transaction_lock(session, "load_financial_universe"):
        raise BatchLockUnavailable("Financial universe is being updated")
    if (completed := _completed_batch(session, task_id)) is not None:
        return completed

    year = summary["year"]
    if year is None:
        year = session.scalar(select(func.max(FinancialFeature.fiscal_year)))
    summary["year"] = year
    if year is not None:
        model_version_id = summary["model_version_id"]
        version = _resolve_version(session, model_version_id)
        if version is None:
            raise ValueError("No requested or production model version is available")
        if version.model_family != VN_DISTRESS:
            raise ValueError("Batch scoring only supports vn_distress model versions")
        run_purpose = "production" if version.stage == PRODUCTION else "shadow"
        summary.update(model_version_id=version.id, model_version=version.version, run_purpose=run_purpose)
        if (
            prepared_model is not None
            and prepared_model[0] == version.id
            and prepared_model[1] == version.artifact_sha256
        ):
            loaded = prepared_model[2]
        else:
            loaded = load_registered_model(version, settings)
        service = ScoringService(loaded)
        _score_universe(session, service, year, summary["overwrite"], run_purpose, summary)
        session.flush()
        if run_purpose == "production" and summary["scored"] > 0:
            summary["alerts_created"] = evaluate_alert_rules(session, summary["task_id"], year, version.version)
        current_version = session.get(ModelVersion, version.id, populate_existing=True)
        if current_version is None or current_version.model_family != VN_DISTRESS:
            raise RuntimeError("Model version changed during batch scoring")
        current_purpose = "production" if current_version.stage == PRODUCTION else "shadow"
        if current_purpose != run_purpose:
            raise RuntimeError("Model version stage changed during batch scoring")
    summary["status"] = "success"
    session.add(_audit(summary, user_id, request_id))
    return summary


def _record_failure(engine: Engine, summary: dict, user_id: int | None, request_id: str | None) -> dict | None:
    try:
        with Session(engine) as session, session.begin():
            if (completed := _completed_batch(session, summary["task_id"])) is not None:
                return completed
            session.add(_audit(summary, user_id, request_id))
    except SQLAlchemyError:
        logger.exception("batch_scoring_failure_audit_unavailable", extra={"job": summary})
    return None


@celery_app.task(name=RUN_BATCH_SCORING, bind=True, acks_late=True, max_retries=3, track_started=True, ignore_result=False)
def run_batch_scoring(
    self: Task, year: int | None, model_version_id: int | None = None, *, overwrite: bool = False,
    user_id: int | None = None, request_id: str | None = None,
) -> dict:
    if year is not None and (type(year) is not int or not 1 <= year <= 9999):
        raise ValueError("year must be an integer from 1 to 9999")
    settings = get_settings()
    summary = {
        "task_id": self.request.id or str(uuid4()), "year": year, "model_version_id": model_version_id,
        "model_version": None, "run_purpose": None, "overwrite": overwrite, "total_companies": 0,
        "scored": 0, "skipped": 0, "ineligible_entity": 0, "errors": 0, "alerts_created": 0,
    }
    logger.info("batch_scoring_started", extra={"job": summary | {"attempt": self.request.retries + 1}})
    engine = create_database_engine(settings.database_url, pooled=False)
    try:
        prepared_model = _prepare_model(engine, settings, summary)
        with Session(engine) as session, session.begin():
            summary = _run_batch(session, settings, summary, user_id, request_id, prepared_model=prepared_model)
    except Exception as exc:
        if isinstance(exc, (DBAPIError, BatchLockUnavailable)) and self.request.retries < self.max_retries:
            delay = 2 ** self.request.retries
            logger.warning("batch_scoring_retry", extra={"job": summary | {"delay_seconds": delay}}, exc_info=True)
            raise self.retry(exc=exc, countdown=delay)
        summary.update(
            status="failed",
            scored=0,
            skipped=0,
            ineligible_entity=0,
            alerts_created=0,
            errors=summary["errors"] + 1,
            error_code=_safe_error_code(exc),
        )
        completed = _record_failure(engine, summary, user_id, request_id)
        if completed is None:
            logger.exception("batch_scoring_failed", extra={"job": summary})
            raise
        summary = completed
    finally:
        engine.dispose()
    if summary.get("run_purpose") == "production" and summary["scored"]:
        try:
            with Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2) as redis:
                redis.set(CACHE_GENERATION_KEY, uuid4().hex)
        except RedisError:
            logger.warning("portfolio_cache_invalidation_failed", extra={"job": summary}, exc_info=True)
    logger.info("batch_scoring_completed", extra={"job": summary})
    return summary
