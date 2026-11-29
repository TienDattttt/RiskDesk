import json
from collections.abc import Callable
from os import fstat
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import BinaryIO

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utc_timestamp
from app.modules.audit.models import AuditLog
from app.modules.companies.schemas import CompanySummary, Contribution
from app.modules.companies.service import CompanyService
from app.modules.inference.loader import LoadedModel
from app.modules.inference.service import ScoringService
from app.modules.reporting.excel import write_workbook
from app.modules.reporting.models import Report
from app.modules.reporting.pdf import write_company_pdf
from app.modules.reporting.schemas import ReportType
from app.modules.screening.schemas import FilterRequest
from app.modules.screening.service import ScreeningService
from app.modules.users.models import User
from app.modules.watchlist.service import WatchlistService


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FORMATS = {"company": (".pdf", "application/pdf"), "watchlist": (".xlsx", XLSX), "screening": (".xlsx", XLSX)}


def report_details(report: Report) -> dict:
    if report.details is None:
        return {"model_versions": [report.model_version]}
    return json.loads(report.details)


def _storage_key(user_id: int, report_id: int, extension: str) -> PurePosixPath:
    return PurePosixPath(str(user_id), f"{report_id}{extension}")


def _recorded_path(key: PurePosixPath) -> str:
    return (PurePosixPath("storage/reports") / key).as_posix()


class ReportingService:
    def __init__(self, session: Session, user: User, request_id: str, storage: Path) -> None:
        self.session = session
        self.user = user
        self.request_id = request_id
        self.storage = storage.resolve()

    def company(self, ticker: str, model: LoadedModel | None, year: int | None = None) -> Report:
        companies = CompanyService(self.session)
        company, score, history, peers = companies.report_snapshot(ticker, years=5, year=year)
        subject = CompanySummary.model_validate(company)
        created_at = self.session.execute(select(utc_timestamp())).scalar_one()
        breakdown_source = "stored" if score.contributions else "unavailable"
        if not score.contributions and model is not None and model.model_version == score.model_version:
            inputs = companies.model_inputs(company.id, score.fiscal_year)
            points = ScoringService(model).reproduce_contributions(score.score, inputs)
            if points:
                score.contributions = sorted(
                    (Contribution(feature=point.feature, contribution=point.contribution) for point in points),
                    key=lambda point: (-abs(point.contribution), point.feature),
                )
                breakdown_source = "reproduced"
        details = {
            "ticker": company.ticker,
            "fiscal_year": score.fiscal_year,
            "model_versions": sorted({point.model_version for point in history.items}),
            "breakdown_source": breakdown_source,
        }
        return self._create(
            "company", score.model_version, details,
            lambda path: write_company_pdf(
                path, subject, score, history, peers, created_at, reproduced=breakdown_source == "reproduced",
            ),
            company_id=company.id, created_at=created_at,
        )

    def watchlist(self, watchlist_id: int) -> Report:
        watchlist, items = WatchlistService(self.session, self.user).export_rows(watchlist_id)
        versions = sorted({score.model_version for _, score in items if score is not None})
        model_version = versions[0] if len(versions) == 1 else ("mixed" if versions else "none")
        headers = ("Ticker", "Company", "Score", "Risk level", "Fiscal year", "Model version", "Status", "Note")
        rows = (
            (
                item.ticker, item.company_name,
                score.score if score else None, score.risk_level if score else None,
                score.fiscal_year if score else None, score.model_version if score else None,
                item.status, item.note,
            )
            for item, score in items
        )
        return self._create(
            "watchlist", model_version,
            {"watchlist_id": watchlist.id, "row_count": len(items), "model_versions": versions},
            lambda path: write_workbook(path, "Watchlist", headers, rows),
        )

    def screening(self, filters: FilterRequest, model: LoadedModel) -> Report:
        items = ScreeningService(self.session, self.user.id).filter(filters, model)
        headers = ("Ticker", "Company", "Exchange", "Fiscal year", "Score", "Model version", *model.feature_names)
        rows = (
            (item.ticker, item.name, item.exchange, item.fiscal_year, item.score, item.model_version,
             *(item.features.get(name) for name in model.feature_names))
            for item in items
        )
        return self._create(
            "screening", model.model_version,
            {"filters": filters.model_dump(mode="json", exclude_none=True), "row_count": len(items), "model_versions": [model.model_version]},
            lambda path: write_workbook(path, "Screening", headers, rows),
        )

    def list(self) -> list[Report]:
        query = select(Report).order_by(Report.created_at.desc(), Report.id.desc())
        if self.user.role != "admin":
            query = query.where(Report.generated_by == self.user.id)
        return list(self.session.scalars(query))

    def download(self, report_id: int) -> tuple[BinaryIO, str, str, int]:
        report = self.session.scalar(
            select(Report).where(Report.id == report_id, Report.generated_by == self.user.id)
        )
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found")
        if report.report_type not in FORMATS:
            raise HTTPException(status_code=404, detail="Report file not found")
        extension, media_type = FORMATS[report.report_type]
        key = _storage_key(report.generated_by, report.id, extension)
        path = self.storage / key
        if report.file_path != _recorded_path(key) or path.resolve() != path or not path.is_file():
            raise HTTPException(status_code=404, detail="Report file not found")
        try:
            file = path.open("rb")
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Report file not found") from None
        try:
            size = fstat(file.fileno()).st_size
            self._audit(report, "report.download")
            self.session.commit()
        except BaseException:
            file.close()
            raise
        return file, f"{report.report_type}-{report_id}{extension}", media_type, size

    def _create(
        self,
        report_type: ReportType,
        model_version: str,
        details: dict,
        write: Callable[[Path], None],
        **report_fields,
    ) -> Report:
        extension, _ = FORMATS[report_type]
        owner_id = self.user.id
        directory = self.storage / str(owner_id)
        if directory.is_symlink():
            raise OSError("Report storage directory must not be a symbolic link")
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        report = Report(
            report_type=report_type, generated_by=owner_id, model_version=model_version,
            file_path="", details=json.dumps(details), **report_fields,
        )
        with TemporaryDirectory(dir=directory, prefix=".report-") as staging:
            temporary_file = Path(staging) / f"export{extension}"
            write(temporary_file)
            self.session.add(report)
            self.session.flush()
            key = _storage_key(owner_id, report.id, extension)
            path = self.storage / key
            report.file_path = _recorded_path(key)
            self._audit(report, "report.create")
            temporary_file.replace(path)
            try:
                self.session.commit()
            except Exception:
                path.unlink(missing_ok=True)
                raise
        return report

    def _audit(self, report: Report, action: str) -> None:
        self.session.add(AuditLog(
            user_id=self.user.id,
            action=action,
            entity_type="report",
            entity_id=str(report.id),
            request_id=self.request_id,
            payload=json.dumps({
                "report_type": report.report_type,
                "company_id": report.company_id,
                "model_version": report.model_version,
                **report_details(report),
            }),
        ))
