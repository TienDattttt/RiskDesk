from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from app.core.client_ip import client_ip
from app.core.rate_limit import enforce_rate_limit, rate_limit_key
from app.modules.portfolio.router import Service
from app.modules.portfolio.schemas import Summary, Trend

router = APIRouter(prefix="/api/v1/public", tags=["public"])


class PublicOverview(BaseModel):
    summary: Summary
    trend: Trend


@router.get("/overview")
def overview(request: Request, response: Response, service: Service) -> PublicOverview:
    peer = client_ip(request, request.app.state.settings.trusted_proxies)
    enforce_rate_limit(request.app.state.redis, rate_limit_key("public-overview", peer), 60, 60, fail_closed=True)
    response.headers["Cache-Control"] = "no-store"
    return PublicOverview(summary=service.summary(None), trend=service.trend(5))
