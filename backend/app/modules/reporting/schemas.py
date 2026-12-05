from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.modules.screening.schemas import BaseFilterRequest
from app.modules.watchlist.schemas import UtcTimestamp


ReportType = Literal["company", "watchlist", "screening", "bankruptcy"]


class ScreeningReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filters: BaseFilterRequest


class ReportCreated(BaseModel):
    report_id: int
    download_url: str


class ReportSummary(ReportCreated):
    report_type: str
    company_id: int | None
    ticker: str | None = None
    fiscal_year: int | None = None
    watchlist_id: int | None = None
    assessment_id: int | None = None
    display_name: str | None = None
    file_available: bool = True
    generated_by: int
    model_version: str
    model_versions: list[str]
    created_at: UtcTimestamp
