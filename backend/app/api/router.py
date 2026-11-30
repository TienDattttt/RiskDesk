from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import check_database
from app.modules.admin.router import router as admin_router
from app.modules.bankruptcy.router import router as bankruptcy_router
from app.modules.alerts.router import router as alerts_router
from app.modules.analytics.router import router as analytics_router
from app.modules.auth.router import router as auth_router
from app.modules.companies.router import router as companies_router
from app.modules.inference.router import router as inference_router
from app.modules.model_versions.runtime import resolve_active_model
from app.modules.portfolio.router import router as portfolio_router
from app.modules.reporting.router import router as reporting_router
from app.modules.screening.router import router as screening_router
from app.modules.watchlist.router import router as watchlist_router

router = APIRouter()
router.include_router(bankruptcy_router)
router.include_router(auth_router)
router.include_router(companies_router)
router.include_router(inference_router)
router.include_router(portfolio_router)
router.include_router(analytics_router)
router.include_router(screening_router)
router.include_router(watchlist_router)
router.include_router(alerts_router)
router.include_router(reporting_router)
router.include_router(admin_router)


@router.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", tags=["health"], responses={503: {"description": "Dependency unavailable"}})
def ready(request: Request) -> JSONResponse:
    state = request.app.state
    checks = {"database": "ok", "redis": "ok", "model": "unavailable"}

    try:
        check_database(state.engine)
    except SQLAlchemyError:
        checks["database"] = "unavailable"
    else:
        model, _ = resolve_active_model(state)
        if model is not None:
            checks["model"] = "ok"

    try:
        if not state.redis.ping():
            checks["redis"] = "unavailable"
    except RedisError:
        checks["redis"] = "unavailable"

    healthy = all(result == "ok" for result in checks.values())
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={"status": "ready" if healthy else "not_ready", "checks": checks},
    )
