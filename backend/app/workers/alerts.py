import logging
from uuid import uuid4

from celery import Task
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import acquire_transaction_lock, create_database_engine
from app.modules.alerts.evaluator import evaluate_alert_rules as evaluate_batch_rules
from app.modules.model_versions.registry import VN_DISTRESS, get_production_version
from app.workers.celery_app import celery_app
from app.workers.scoring import BatchLockUnavailable


logger = logging.getLogger(__name__)


@celery_app.task(
    name="alerts.evaluate_batch",
    acks_late=True,
    autoretry_for=(DBAPIError, BatchLockUnavailable),
    retry_backoff=True,
    max_retries=3,
)
def evaluate_batch_alerts(batch_id: str, fiscal_year: int, model_version: str) -> int:
    """Call after the full scoring batch has committed, reusing its UUID on retry."""
    return _evaluate(fiscal_year, batch_id, model_version)


@celery_app.task(
    name="alerts.evaluate_rules",
    bind=True,
    acks_late=True,
    autoretry_for=(DBAPIError, BatchLockUnavailable),
    retry_backoff=True,
    max_retries=3,
)
def evaluate_alert_rules(self: Task, year: int) -> int:
    return _evaluate(year, self.request.id or str(uuid4()))


def _evaluate(year: int, batch_id: str, model_version: str | None = None) -> int:
    engine = create_database_engine(get_settings().database_url, pooled=False)
    try:
        with Session(engine) as session, session.begin():
            # Acquire the same lock before locking alert_rules to prevent AB-BA deadlocks with scoring.
            if not acquire_transaction_lock(session, "load_financial_universe"):
                raise BatchLockUnavailable("Financial universe is being updated")
            if model_version is None:
                version = get_production_version(session, family=VN_DISTRESS)
                if version is None:
                    raise ValueError("No production model version is available")
                model_version = version.version
            created = evaluate_batch_rules(session, batch_id, year, model_version)
    finally:
        engine.dispose()
    logger.info("alert_evaluation_completed", extra={"job": {
        "task_id": batch_id, "year": year, "model_version": model_version, "alerts_created": created,
    }})
    return created
