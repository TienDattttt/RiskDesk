from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from app.modules.audit.middleware import audit_action
from app.api.deps import DBSession, require_role
from app.core.rate_limit import enforce_rate_limit, rate_limit_key
from app.modules.inference.router import ModelDependency
from app.modules.model_versions.runtime import (
    active_production_version_name,
    resolve_active_model,
)
from app.modules.reporting.models import Report
from app.modules.reporting.schemas import ReportCreated, ReportSummary, ScreeningReportRequest
from app.modules.reporting.service import XLSX, ReportingService, report_details
from app.modules.users.models import User
from app.modules.watchlist.schemas import MAX_SQL_ID, Ticker


router = APIRouter(prefix="/api/v1/reports", tags=["reports"])
ResourceId = Annotated[int, Path(ge=1, le=MAX_SQL_ID)]
Reader = Annotated[User, Depends(require_role("viewer", "analyst", "admin"))]


def require_report_budget(request: Request, user: Reader) -> None:
    enforce_rate_limit(request.app.state.redis, rate_limit_key("reports-user", str(user.id)), 10, 60)


report_budget = [Depends(require_report_budget)]


def get_service(session: DBSession, user: Reader, request: Request) -> ReportingService:
    return ReportingService(session, user, request.state.request_id, request.app.state.settings.reports_storage_path)


Service = Annotated[ReportingService, Depends(get_service)]


def _created(request: Request, report: Report) -> ReportCreated:
    return ReportCreated(report_id=report.id, download_url=request.url_for("download_report", id=report.id).path)


@router.post("/company/{ticker}", status_code=status.HTTP_201_CREATED, dependencies=report_budget)
@audit_action("report.company_report", failures_only=True)
def company_report(
    ticker: Ticker, request: Request, service: Service, session: DBSession,
    year: Annotated[int | None, Query(ge=1, le=9999)] = None,
) -> ReportCreated:
    model, _ = resolve_active_model(request.app.state, session)
    return _created(request, service.company(ticker, model, year))


@router.post(
    "/watchlist/{id}",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role("analyst", "admin")), *report_budget],
)
@audit_action("report.watchlist_report", failures_only=True)
def watchlist_report(id: ResourceId, request: Request, service: Service, session: DBSession) -> ReportCreated:
    version = active_production_version_name(request.app.state, session)
    return _created(request, service.watchlist(id, model_version=version))


@router.post("/screening", status_code=status.HTTP_201_CREATED, dependencies=report_budget)
@audit_action("report.screening_report", failures_only=True)
def screening_report(
    body: ScreeningReportRequest, request: Request, service: Service, model: ModelDependency,
) -> ReportCreated:
    return _created(request, service.screening(body.filters, model))


@router.post("/bankruptcy/{assessment_id}", status_code=status.HTTP_201_CREATED, dependencies=report_budget)
@audit_action("report.bankruptcy_report", failures_only=True)
def bankruptcy_report(
    assessment_id: ResourceId, request: Request, service: Service,
) -> ReportCreated:
    return _created(request, service.bankruptcy(assessment_id, state=request.app.state))


@router.get("")
@audit_action("report.list_reports", failures_only=True)
def list_reports(request: Request, response: Response, service: Service) -> list[ReportSummary]:
    response.headers["Cache-Control"] = "private, no-store"
    return [
        ReportSummary(
            **_created(request, report).model_dump(),
            report_type=report.report_type,
            company_id=report.company_id,
            ticker=details.get("ticker"),
            fiscal_year=details.get("fiscal_year"),
            watchlist_id=details.get("watchlist_id"),
            assessment_id=details.get("assessment_id"),
            display_name=details.get("display_name"),
            file_available=service.is_file_available(report),
            generated_by=report.generated_by,
            model_version=report.model_version,
            model_versions=details["model_versions"],
            created_at=report.created_at,
        )
        for report in service.list()
        for details in (report_details(report),)
    ]


@router.get(
    "/{id}/download",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/pdf": {}, XLSX: {}}}},
)
@audit_action("report.download_report", failures_only=True)
def download_report(id: ResourceId, service: Service) -> StreamingResponse:
    file, filename, media_type, size = service.download(id)
    return StreamingResponse(
        iter(partial(file.read, 64 * 1024), b""),
        media_type=media_type,
        headers={
            "Accept-Ranges": "none",
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(size),
        },
        background=BackgroundTask(file.close),
    )


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
@audit_action("report.delete_report", failures_only=True)
def delete_report(id: ResourceId, service: Service) -> None:
    service.delete(id)
