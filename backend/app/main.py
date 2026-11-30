import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from threading import RLock

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis import Redis
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import State

from app import __version__
from app.api.router import router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import REQUEST_ID_HEADER, RequestIDMiddleware, configure_logging
from app.db.session import create_database_engine
from app.modules.audit.middleware import AuditMiddleware
from app.modules.inference.loader import load_model
from app.modules.model_versions.registry import production_version
from app.modules.model_versions.runtime import activate_model
from app.workers.celery_app import create_celery_app


logger = logging.getLogger(__name__)


def load_startup_model(state: State) -> None:
    try:
        version = production_version(state.session_factory)
    except SQLAlchemyError:
        logger.warning("model_registry_unavailable_at_startup", exc_info=True)
        return
    if version is None:
        state.bootstrap_model = state.model = load_model(state.settings.model_path)
    else:
        activate_model(state, version)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as resources:
            app.state.engine = create_database_engine(settings.database_url)
            resources.push_async_callback(run_in_threadpool, app.state.engine.dispose)
            app.state.session_factory = sessionmaker(bind=app.state.engine, expire_on_commit=False)
            app.state.redis = Redis.from_url(
                settings.redis_url, socket_connect_timeout=2, socket_timeout=2,
            )
            resources.push_async_callback(run_in_threadpool, app.state.redis.close)
            app.state.celery = create_celery_app(settings)
            resources.push_async_callback(run_in_threadpool, app.state.celery.close)
            app.state.model_lock = RLock()
            app.state.models = {}
            app.state.model = app.state.bootstrap_model = app.state.active_model_version = None
            await run_in_threadpool(load_startup_model, app.state)
            from app.modules.bankruptcy.service import load_release
            app.state.bankruptcy_model = None
            try:
                app.state.bankruptcy_model = await run_in_threadpool(load_release, settings.bankruptcy_release_path)
            except Exception:
                logger.warning('bankruptcy_release_unavailable', exc_info=True)
            try:
                yield
            finally:
                app.state.model = None
                app.state.models.clear()

    app = FastAPI(title="Financial Distress API", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(AuditMiddleware)
    app.add_middleware(RequestIDMiddleware)
    register_exception_handlers(app)
    app.include_router(router)
    return app


app = create_app()
