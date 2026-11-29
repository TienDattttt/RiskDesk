from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from app.api.deps import CurrentUser, DBSession
from app.modules.inference.router import ModelDependency
from app.modules.model_versions.runtime import resolve_active_model
from app.modules.reporting.models import Report
from app.modules.reporting.schemas import ReportCreated, ReportSummary, ScreeningReportRequest
from app.modules.reporting.service import XLSX, ReportingService, report_details
from app.modules.watchlist.schemas import MAX_SQL_ID, Ticker


router = APIRouter(prefix="/api/v1/reports", tags=["reports"])
ResourceId = Annotated[int, Path(ge=1, le=MAX_SQL_ID)]


def get_service(session: DBSession, user: CurrentUser, request: Request) -> ReportingService:
    return ReportingService(session, user, request.state.request_id, request.app.state.settings.reports_storage_path)


Service = Annotated[ReportingService, Depends(get_service)]


def _created(request: Request, report: Report) -> ReportCreated:
    return ReportCreated(report_id=report.id, download_url=request.url_for("download_report", id=report.id).path)


@router.post("/company/{ticker}", status_code=status.HTTP_201_CREATED)
def company_report(
    ticker: Ticker, request: Request, service: Service, session: DBSession,
    year: Annotated[int | None, Query(ge=1, le=9999)] = None,
) -> ReportCreated:
    model, _ = resolve_active_model(request.app.state, session)
    return _created(request, service.company(ticker, model, year))


@router.post("/watchlist/{id}", status_code=status.HTTP_201_CREATED)
def watchlist_report(id: ResourceId, request: Request, service: Service) -> ReportCreated:
    return _created(request, service.watchlist(id))


@router.post("/screening", status_code=status.HTTP_201_CREATED)
def screening_report(
    body: ScreeningReportRequest, request: Request, service: Service, model: ModelDependency,
) -> ReportCreated:
    return _created(request, service.screening(body.filters, model))


@router.get("")
def list_reports(request: Request, response: Response, service: Service) -> list[ReportSummary]:
    response.headers["Cache-Control"] = "private, no-store"
    return [
        ReportSummary(
            **_created(request, report).model_dump(),
            report_type=report.report_type, company_id=report.company_id, generated_by=report.generated_by,
            model_version=report.model_version, model_versions=report_details(report)["model_versions"],
            created_at=report.created_at,
        )
        for report in service.list()
    ]


@router.get(
    "/{id}/download",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/pdf": {}, XLSX: {}}}},
)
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
