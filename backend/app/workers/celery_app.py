from datetime import timedelta

from celery import Celery
from celery.schedules import crontab
from celery.signals import setup_logging

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging

RUN_BATCH_SCORING = "scoring.run_batch"
CLEANUP_OLD_REPORTS = "reports.cleanup"


def create_celery_app(settings: Settings) -> Celery:
    app = Celery(
        "financial_distress", broker=settings.redis_url, backend=settings.redis_url,
        include=["app.workers.alerts", "app.workers.scoring", "app.workers.reports"],
        set_as_current=False,
    )
    app.conf.update(
        broker_connection_retry_on_startup=True,
        broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 2},
        redis_socket_connect_timeout=2,
        redis_socket_timeout=2,
        accept_content=["json"],
        task_serializer="json",
        result_serializer="json",
        task_ignore_result=True,
        result_expires=timedelta(days=7),
        timezone="Asia/Ho_Chi_Minh",
        beat_schedule={
            "weekly-batch-scoring": {
                "task": RUN_BATCH_SCORING,
                "schedule": crontab(hour=2, minute=0, day_of_week="sun"),
                "kwargs": {"year": None, "overwrite": False},
            },
            "weekly-report-cleanup": {
                "task": CLEANUP_OLD_REPORTS,
                "schedule": crontab(hour=3, minute=0, day_of_week="sun"),
                "args": (settings.reports_retention_days,),
            },
        },
    )
    return app


settings = get_settings()
celery_app = create_celery_app(settings)


@setup_logging.connect
def setup_worker_logging(**_kwargs: object) -> None:
    configure_logging(settings.log_level)
