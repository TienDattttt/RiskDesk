import json
from dataclasses import replace
from datetime import datetime
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy import select

from app.db.base import Base
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.companies.models import Company, FinancialFeature
from app.modules.inference.service import ScoringService
from app.modules.reporting.models import Report
from app.modules.scores.models import Score
from app.modules.watchlist.models import Watchlist, WatchlistItem, WatchlistView


REPORTS = "/api/v1/reports"
FILTERS = {"year": 2025, "conditions": {"leverage": {"operator": "gt", "value": 0.7}}}


@pytest.fixture
def reporting(seeded_settings, database, tmp_path, login):
    tables = [model.__table__ for model in (Watchlist, WatchlistItem, WatchlistView, Report)]
    Base.metadata.create_all(database, tables=tables)
    storage = tmp_path / "storage" / "reports"
    settings = seeded_settings.model_copy(update={"reports_storage_path": storage})
    try:
        with TestClient(create_app(settings)) as client:
            with client.app.state.session_factory.begin() as session:
                companies = [Company(ticker=ticker, name=name, exchange="HOSE") for ticker, name in [
                    ("AAA", "Công ty Ánh Dương"), ("BBB", "Bình Minh"), ("CCC", "Chưa chấm điểm"),
                ]]
                session.add_all(companies)
                session.flush()
                for company, leverage, assets in zip(companies, [0.8, 0.2, 0.1], [100, 100, 300], strict=True):
                    session.add(FinancialFeature(company_id=company.id, fiscal_year=2025, feature_data=json.dumps({
                        "industry": "Materials", "total_assets": assets, "leverage": leverage,
                    })))
                for company, year, score, version, breakdown in [
                    (companies[0], 2025, 0.82, "test-v1", '{"feature_contributions":{"leverage":0.6,"liquidity":-0.2}}'),
                    (companies[0], 2024, 0.35, "historical", None),
                    (companies[1], 2025, 0.25, "retired", None),
                ]:
                    session.add(Score(
                        company_id=company.id, fiscal_year=year, score=score, prediction=score >= 0.7,
                        threshold=0.7, model_version=version, breakdown=breakdown,
                        scored_at=datetime(2026, 1, 1),
                    ))
            users = {role: login(client, role) for role in ("admin", "analyst", "viewer")}
            headers = {role: {"Authorization": f"Bearer {user['access_token']}"} for role, user in users.items()}
            yield client, headers, users["analyst"]["user_info"]["id"], storage
    finally:
        Base.metadata.drop_all(database, tables=tables)


def test_company_pdf_roundtrip_and_report_ownership(reporting):
    client, headers, user_id, storage = reporting
    created = client.post(f"{REPORTS}/company/aaa", headers=headers["analyst"] | {"X-Request-ID": "pdf-export"})
    assert created.status_code == 201, created.text
    report_id = created.json()["report_id"]
    url = created.json()["download_url"]
    assert url == f"{REPORTS}/{report_id}/download"
    download = client.get(url, headers=headers["analyst"] | {
        "X-Request-ID": "pdf-download", "Range": "bytes=99999999-",
    })
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/pdf"
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.content == (storage / str(user_id) / f"{report_id}.pdf").read_bytes()
    pdf = PdfReader(BytesIO(download.content))
    content = " ".join(page.extract_text() for page in pdf.pages)
    for label in ("AAA", "Công ty Ánh Dương", "82,0%", "Rủi ro cao", "Yếu tố ảnh hưởng đến dự báo", "Đòn bẩy tài chính",
                  "Lịch sử dự báo", "2024", "Đối chiếu với doanh nghiệp cùng quy mô", "Dự báo cho năm 2026",
                  "Điểm lịch sử được tính lại từ số liệu đã thu thập."):
        assert label in content
    assert "test-v1" not in content and "0.3500" not in content
    assert any(page.images for page in pdf.pages)
    assert client.get(url).status_code == 401
    assert client.get(url, headers=headers["viewer"]).status_code == 404
    assert client.get(url, headers=headers["admin"]).status_code == 404
    assert client.get(REPORTS, headers=headers["viewer"]).json() == []
    listed = client.get(REPORTS, headers=headers["analyst"]).json()
    assert listed == client.get(REPORTS, headers=headers["admin"]).json()
    assert len(listed) == 1
    assert listed[0]["report_id"] == report_id
    assert listed[0]["model_version"] == "test-v1"
    assert "file_path" not in listed[0]
    with client.app.state.session_factory() as session:
        report = session.get(Report, report_id)
        assert report.file_path == f"storage/reports/{user_id}/{report_id}.pdf"
        logs = session.scalars(select(AuditLog).where(
            AuditLog.entity_type == "report", AuditLog.entity_id == str(report_id),
        ).order_by(AuditLog.id)).all()
        assert [(log.action, log.user_id, log.request_id) for log in logs] == [
            ("report.create", user_id, "pdf-export"), ("report.download", user_id, "pdf-download"),
        ]
        for log in logs:
            assert log.created_at is not None
            assert json.loads(log.payload)["model_versions"] == ["historical", "test-v1"]


def test_company_pdf_matches_the_requested_period_without_using_later_scores(reporting):
    client, headers, _, _ = reporting
    analyst = headers["analyst"]
    created = client.post(f"{REPORTS}/company/aaa?year=2024", headers=analyst)
    assert created.status_code == 201, created.text
    download = client.get(created.json()["download_url"], headers=analyst)
    content = " ".join(page.extract_text() for page in PdfReader(BytesIO(download.content)).pages)
    assert "Báo cáo năm 2024" in content
    assert "35,0%" in content
    assert "82,0%" not in content
    assert client.post(f"{REPORTS}/company/aaa?year=2023", headers=analyst).status_code == 404


def test_watchlist_workbook_keeps_rows_and_has_no_view_side_effect(reporting):
    client, headers, user_id, _ = reporting
    analyst = headers["analyst"]
    watchlist = client.post("/api/v1/watchlists", headers=analyst, json={"name": "Credit review"}).json()["id"]
    for ticker in ("AAA", "BBB", "CCC"):
        added = client.post(f"/api/v1/watchlists/{watchlist}/items", headers=analyst, json={
            "ticker": ticker, "note": "=1+2" if ticker == "AAA" else "Đã liên hệ\u0001",
            "status": "under_review",
        })
        assert added.status_code == 201, added.text
    assert client.post(f"{REPORTS}/watchlist/{watchlist}", headers=headers["viewer"]).status_code == 404
    created = client.post(f"{REPORTS}/watchlist/{watchlist}", headers=analyst)
    assert created.status_code == 201, created.text
    download = client.get(created.json()["download_url"], headers=analyst)
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    with BytesIO(download.content) as file:
        sheet = load_workbook(file).active
        assert sheet.freeze_panes == "A2"
        assert sheet["A1"].font.bold
        assert sheet.column_dimensions["B"].width >= len("Công ty Ánh Dương")
        columns = [cell.value for cell in sheet[1]]
        rows = [dict(zip(columns, values, strict=True)) for values in sheet.iter_rows(min_row=2, values_only=True)]
        assert [row["Ticker"] for row in rows] == ["AAA", "BBB", "CCC"]
        assert [row["Score"] for row in rows] == [0.82, 0.25, None]
        assert [row["Model version"] for row in rows] == ["test-v1", "retired", None]
        assert rows[0]["Status"] == "under_review"
        assert rows[0]["Note"] == "=1+2" and sheet.cell(2, columns.index("Note") + 1).data_type == "s"
        assert rows[1]["Note"] == "Đã liên hệ�"
    with client.app.state.session_factory() as session:
        assert session.get(WatchlistView, (watchlist, user_id)) is None
        logs = session.scalars(select(AuditLog).where(AuditLog.entity_type == "report").order_by(AuditLog.id)).all()
        assert [log.action for log in logs] == ["report.create", "report.download"]
        for log in logs:
            payload = json.loads(log.payload)
            assert payload["watchlist_id"] == watchlist
            assert payload["model_versions"] == ["retired", "test-v1"]


def test_screening_export_uses_filters_and_active_model(reporting):
    client, headers, _, _ = reporting
    analyst = headers["analyst"]
    assert client.post(f"{REPORTS}/screening", headers=analyst, json={"filters": {}}).status_code == 422
    for body, tickers in [
        ({"filters": FILTERS}, ["AAA"]),
        ({"filters": {**FILTERS, "conditions": {"score": {"operator": "gt", "value": 1}}}}, []),
    ]:
        result = client.post(f"{REPORTS}/screening", headers=analyst, json=body)
        assert result.status_code == 201, result.text
        download = client.get(result.json()["download_url"], headers=analyst)
        assert download.status_code == 200
        with BytesIO(download.content) as file:
            sheet = load_workbook(file).active
            assert [row[0] for row in sheet.iter_rows(min_row=2, values_only=True)] == tickers
            assert {cell.value for cell in sheet[1]} >= {"Score", "Model version", "leverage"}

    version = "sha256:" + "a" * 64
    client.app.state.model = replace(client.app.state.model, model_version=version)
    response = client.post(f"{REPORTS}/screening", headers=analyst, json={"filters": FILTERS})
    assert response.status_code == 201, response.text
    assert client.get(REPORTS, headers=analyst).json()[0]["model_versions"] == [version]
    with client.app.state.session_factory() as session:
        log = session.scalar(select(AuditLog).where(
            AuditLog.entity_type == "report", AuditLog.entity_id == str(response.json()["report_id"]),
        ))
        assert json.loads(log.payload)["model_version"] == version


def test_missing_data_and_missing_file_do_not_create_success_audit(reporting):
    client, headers, user_id, storage = reporting
    analyst = headers["analyst"]
    assert client.post(f"{REPORTS}/company/CCC", headers=analyst).status_code == 404
    assert client.post(f"{REPORTS}/company/MISSING", headers=analyst).status_code == 404
    assert client.get(REPORTS, headers=analyst).json() == []
    created = client.post(f"{REPORTS}/company/BBB", headers=analyst).json()
    (storage / str(user_id) / f"{created['report_id']}.pdf").unlink()
    assert client.get(created["download_url"], headers=analyst).status_code == 404
    with client.app.state.session_factory() as session:
        assert session.scalars(select(AuditLog.action).where(AuditLog.entity_type == "report")).all() == ["report.create"]


def test_reproduces_legacy_breakdown_only_when_stored_probability_matches(reporting):
    client, headers, _, _ = reporting
    analyst = headers["analyst"]
    result = ScoringService(client.app.state.model).score_single({"leverage": 0.8, "liquidity": -0.1})
    with client.app.state.session_factory.begin() as session:
        company_id = session.scalar(select(Company.id).where(Company.ticker == "AAA"))
        row = session.scalar(select(Score).where(Score.company_id == company_id, Score.fiscal_year == 2025))
        row.score = result.score
        row.prediction = bool(result.prediction)
        row.breakdown = None
        features = session.scalar(select(FinancialFeature).where(FinancialFeature.company_id == company_id))
        features.feature_data = '{"leverage":0.8,"liquidity":-0.1,"total_assets":100}'

    def export():
        response = client.post(f"{REPORTS}/company/AAA", headers=analyst)
        assert response.status_code == 201, response.text
        file = client.get(response.json()["download_url"], headers=analyst)
        assert file.status_code == 200
        return PdfReader(BytesIO(file.content))

    reproduced = export()
    assert any(page.images for page in reproduced.pages)
    assert "Diễn giải được tính lại từ số liệu tài chính của kỳ báo cáo." in reproduced.pages[0].extract_text()
    with client.app.state.session_factory.begin() as session:
        row = session.scalar(select(Score).where(Score.company_id == company_id, Score.fiscal_year == 2025))
        row.score = 0.1
    unavailable = export()
    assert not any(page.images for page in unavailable.pages)
    assert "Chưa có diễn giải cho dự báo này." in unavailable.pages[0].extract_text()
