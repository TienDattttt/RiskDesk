import logging
from datetime import UTC, datetime, timedelta

from app.core.config import get_settings
from app.workers.celery_app import CLEANUP_OLD_REPORTS, celery_app


logger = logging.getLogger(__name__)


@celery_app.task(name=CLEANUP_OLD_REPORTS, acks_late=True, autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def cleanup_old_reports(days: int) -> int:
    if type(days) is not int or not 1 <= days <= 36500:
        raise ValueError("days must be an integer from 1 to 36500")
    root = get_settings().reports_storage_path.resolve()
    cutoff = (datetime.now(UTC) - timedelta(days=days)).timestamp()
    deleted = 0
    if root.is_dir():
        for directory in root.iterdir():
            if (not directory.name.isdecimal() or directory.is_symlink()
                    or directory.resolve() != directory or not directory.is_dir()):
                continue
            for path in directory.iterdir():
                if (path.suffix not in {".pdf", ".xlsx"} or not path.stem.isdecimal()
                        or path.is_symlink() or path.resolve() != path):
                    continue
                try:
                    if path.is_file() and path.stat().st_mtime < cutoff:
                        path.unlink()
                        deleted += 1
                except FileNotFoundError:
                    continue
    logger.info("report_cleanup_completed", extra={"job": {"retention_days": days, "files_deleted": deleted}})
    return deleted
