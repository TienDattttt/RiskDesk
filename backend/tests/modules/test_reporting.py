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
from app.modules.screening.models import ScreeningView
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
                    (companies[0], 2024, 0.35, "test-v1", None),
                    (companies[0], 2024, 0.99, "historical", None),
                    (companies[1], 2025, 0.25, "test-v1", None),
                    (companies[2], 2025, 0.99, "retired", None),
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
    for label in ("AAA", "Công ty Ánh Dương", "0,820", "Rủi ro cao", "Yếu tố ảnh hưởng đến dự báo", "Đòn bẩy tài chính",
                  "Lịch sử dự báo", "2024", "Đối chiếu với doanh nghiệp cùng quy mô", "Dự báo cho năm 2026",
                  "test-v1", "0,700", "UTC", "retrospective research, not point-in-time backtest", "Chưa hiệu chuẩn xác suất"):
        assert label in content
    assert "82,0%" not in content and "0.3500" not in content
    assert any(page.images for page in pdf.pages)
    assert client.get(url).status_code == 401
    assert client.get(url, headers=headers["viewer"]).status_code == 404
    assert client.get(url, headers=headers["admin"]).status_code == 404
    assert client.get(REPORTS, headers=headers["viewer"]).json() == []
    listed = client.get(REPORTS, headers=headers["analyst"]).json()
    assert client.get(REPORTS, headers=headers["admin"]).json() == []
    assert len(listed) == 1
    assert listed[0]["report_id"] == report_id
    assert listed[0]["model_version"] == "test-v1"
    assert listed[0]["ticker"] == "AAA"
    assert listed[0]["fiscal_year"] == 2025
    assert listed[0]["watchlist_id"] is None
    assert listed[0]["file_available"] is True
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
            assert json.loads(log.payload)["model_versions"] == ["test-v1"]


def test_company_pdf_matches_the_requested_period_without_using_later_scores(reporting):
    client, headers, _, _ = reporting
    analyst = headers["analyst"]
    created = client.post(f"{REPORTS}/company/aaa?year=2024", headers=analyst)
    assert created.status_code == 201, created.text
    download = client.get(created.json()["download_url"], headers=analyst)
    content = " ".join(page.extract_text() for page in PdfReader(BytesIO(download.content)).pages)
    assert "Báo cáo năm 2024" in content
    assert "0,350" in content
    assert "0,820" not in content and "35,0%" not in content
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
    listing = client.get(REPORTS, headers=analyst).json()
    assert listing[0]["display_name"] == "Credit review"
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
        assert [row["Model version"] for row in rows] == ["test-v1", "test-v1", None]
        assert rows[0]["Status"] == "under_review"
        note_cell = sheet.cell(2, columns.index("Note") + 1)
        assert rows[0]["Note"] == "=1+2" and note_cell.data_type == "s"
        assert note_cell.number_format == "@" and note_cell.quotePrefix is True
        assert rows[1]["Note"] == "Đã liên hệ�"
    with client.app.state.session_factory() as session:
        assert session.get(WatchlistView, (watchlist, user_id)) is None
        logs = session.scalars(select(AuditLog).where(AuditLog.entity_type == "report").order_by(AuditLog.id)).all()
        assert [log.action for log in logs] == ["report.create", "report.download"]
        for log in logs:
            payload = json.loads(log.payload)
            assert payload["watchlist_id"] == watchlist
            assert payload["model_versions"] == ["test-v1"]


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
    latest = client.get(REPORTS, headers=analyst).json()[0]
    assert latest["model_versions"] == [version]
    assert latest["fiscal_year"] == 2025
    with client.app.state.session_factory() as session:
        log = session.scalar(select(AuditLog).where(
            AuditLog.entity_type == "report", AuditLog.entity_id == str(response.json()["report_id"]),
        ))
        assert json.loads(log.payload)["model_version"] == version


def test_screening_export_supports_risk_level_and_from_risk_level_consistently(reporting, database):
    client, headers, _, _ = reporting
    analyst = headers["analyst"]
    ScreeningView.__table__.create(database)
    try:
        with client.app.state.session_factory.begin() as session:
            # DDD: 2024 medium boundary (0.35 = threshold * 0.5) -> 2025 medium boundary (0.69995 = threshold - 0.00005)
            ddd = Company(ticker="DDD", name="Duy Tân", exchange="HOSE")
            # EEE: 2024 low boundary (0.34995 = threshold * 0.5 - 0.00005) -> 2025 high boundary (0.7 = threshold)
            eee = Company(ticker="EEE", name="Hòa Bình", exchange="HOSE")
            # FFF: 2024 shadow medium (must be ignored) -> 2025 high (0.8)
            fff = Company(ticker="FFF", name="Phú Mỹ", exchange="HOSE")
            session.add_all([ddd, eee, fff])
            session.flush()
            for company, year, score, purpose in [
                (ddd, 2024, 0.35, "production"),
                (ddd, 2025, 0.69995, "production"),
                (eee, 2024, 0.34995, "production"),
                (eee, 2025, 0.7, "production"),
                (fff, 2024, 0.5, "shadow"),
                (fff, 2025, 0.8, "production"),
            ]:
                session.add(Score(
                    company_id=company.id,
                    fiscal_year=year,
                    score=score,
                    prediction=score >= 0.7,
                    threshold=0.7,
                    model_version="test-v1",
                    run_purpose=purpose,
                    scored_at=datetime(2026, 1, 1),
                ))

        assert client.post(
            f"{REPORTS}/screening", headers=analyst, json={"filters": {"year": 2025, "conditions": {}}},
        ).status_code == 201  # Reports allow the complete year's universe (BaseFilterRequest).

        cases = [
            ("medium-only", {"year": 2025, "conditions": {}, "risk_level": "medium"}, ["DDD"]),
            ("med-to-high", {"year": 2025, "conditions": {}, "from_risk_level": "medium", "risk_level": "high"}, ["AAA"]),
            ("low-to-high", {"year": 2025, "conditions": {}, "from_risk_level": "low", "risk_level": "high"}, ["EEE"]),
            ("unscored", {"year": 2025, "conditions": {}, "risk_level": "unscored"}, ["CCC"]),
            ("year-one", {"year": 1, "conditions": {}, "from_risk_level": "low"}, []),
        ]
        for view_name, filters, expected_tickers in cases:
            filtered = client.post("/api/v1/screening/filter", headers=analyst, json=filters)
            assert filtered.status_code == 200, filtered.text
            filter_tickers = [item["ticker"] for item in filtered.json()]
            assert filter_tickers == expected_tickers

            saved = client.post("/api/v1/screening/views", headers=analyst, json={"name": view_name, "filters": filters})
            assert saved.status_code == 201, saved.text
            replayed = client.get(f"/api/v1/screening/views/{saved.json()['id']}/run", headers=analyst)
            assert replayed.status_code == 200, replayed.text
            assert [item["ticker"] for item in replayed.json()] == expected_tickers

            exported = client.post(f"{REPORTS}/screening", headers=analyst, json={"filters": filters})
            assert exported.status_code == 201, exported.text
            download = client.get(exported.json()["download_url"], headers=analyst)
            assert download.status_code == 200, download.text
            with BytesIO(download.content) as file:
                sheet = load_workbook(file).active
                excel_rows = list(sheet.iter_rows(min_row=2, values_only=True))
                assert [row[0] for row in excel_rows] == expected_tickers
                assert [row[4] for row in excel_rows] == [item["score"] for item in filtered.json()]

            with client.app.state.session_factory() as session:
                report = session.get(Report, exported.json()["report_id"])
                assert json.loads(report.details)["filters"] == {"logic": "AND", **filters}
    finally:
        ScreeningView.__table__.drop(database)


def test_missing_data_and_missing_file_do_not_create_success_audit(reporting):
    client, headers, user_id, storage = reporting
    analyst = headers["analyst"]
    assert client.post(f"{REPORTS}/company/CCC", headers=analyst).status_code == 404
    assert client.post(f"{REPORTS}/company/MISSING", headers=analyst).status_code == 404
    assert client.get(REPORTS, headers=analyst).json() == []
    created = client.post(f"{REPORTS}/company/BBB", headers=analyst).json()
    assert client.get(REPORTS, headers=analyst).json()[0]["file_available"] is True
    (storage / str(user_id) / f"{created['report_id']}.pdf").unlink()
    assert client.get(REPORTS, headers=analyst).json()[0]["file_available"] is False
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


def test_delete_report_owner_only_removes_file_and_audits(reporting):
    client, headers, user_id, storage = reporting
    analyst = headers["analyst"]
    created = client.post(f"{REPORTS}/company/aaa", headers=analyst)
    assert created.status_code == 201
    report_id = created.json()["report_id"]
    path = storage / str(user_id) / f"{report_id}.pdf"
    assert path.is_file()

    assert client.delete(f"{REPORTS}/{report_id}").status_code == 401
    assert client.delete(f"{REPORTS}/{report_id}", headers=headers["viewer"]).status_code == 404
    assert client.delete(f"{REPORTS}/{report_id}", headers=headers["admin"]).status_code == 404
    assert path.is_file()

    deleted = client.delete(
        f"{REPORTS}/{report_id}", headers=analyst | {"X-Request-ID": "report-del-1"},
    )
    assert deleted.status_code == 204
    assert not path.exists()
    assert client.get(REPORTS, headers=analyst).json() == []
    assert client.get(f"{REPORTS}/{report_id}/download", headers=analyst).status_code == 404
    assert client.delete(f"{REPORTS}/{report_id}", headers=analyst).status_code == 404

    with client.app.state.session_factory() as session:
        logs = session.scalars(select(AuditLog).where(
            AuditLog.request_id == "report-del-1", AuditLog.action == "report.delete",
        )).all()
        assert len(logs) == 1
        assert logs[0].entity_id == str(report_id)

    # Deleting a report whose file was already removed from disk still succeeds.
    orphan = client.post(f"{REPORTS}/company/bbb", headers=analyst).json()
    (storage / str(user_id) / f"{orphan['report_id']}.pdf").unlink()
    assert client.delete(f"{REPORTS}/{orphan['report_id']}", headers=analyst).status_code == 204


def test_bankruptcy_pdf_uses_assessment_model_version_not_active_v2_and_exports_when_model_down(reporting):
    from pathlib import Path
    from app.modules.bankruptcy.models import BankruptcyAssessment
    from app.modules.model_versions.models import ModelVersion
    from app.modules.reporting.pdf import write_bankruptcy_pdf
    from app.modules.bankruptcy.service import assessment_detail

    client, headers, user_id, _ = reporting
    analyst = headers["analyst"]
    repo_root = next(
        parent for parent in Path(__file__).resolve().parents if (parent / "release" / "bankruptcy").is_dir()
    )
    base_metrics = json.loads((repo_root / "release" / "bankruptcy" / "metrics.json").read_text(encoding="utf-8"))
    v1_metrics = {**base_metrics, "AP": 0.111, "ROC_AUC": 0.811}
    v2_metrics = {**base_metrics, "AP": 0.999, "ROC_AUC": 0.998}
    features = json.loads((repo_root / "release" / "bankruptcy" / "examples.json").read_text(encoding="utf-8"))[0]["features"]

    with client.app.state.session_factory.begin() as session:
        session.add_all([
            ModelVersion(
                version="bk-v1", model_family="us_bankruptcy", stage="archived",
                artifact_path="missing-v1/model.joblib", artifact_sha256="a" * 64,
                metrics=json.dumps(v1_metrics), feature_names=json.dumps(list(features)),
                threshold=0.059, trained_at=datetime(2025, 1, 1),
            ),
            ModelVersion(
                version="bk-v2", model_family="us_bankruptcy", stage="production",
                artifact_path="missing-v2/model.joblib", artifact_sha256="b" * 64,
                metrics=json.dumps(v2_metrics), feature_names=json.dumps(list(features)),
                threshold=0.059, trained_at=datetime(2026, 1, 1),
            ),
        ])
        row_v1 = BankruptcyAssessment(
            user_id=user_id, display_name="V1 Filing", report_year=2018, target_year=2019,
            market="US", input_unit="dataset_native", model_version="bk-v1",
            artifact_sha256="a" * 64, score=0.42, prediction=True, threshold_used=0.059,
            altman_z=1.5, altman_zone="distress", calibrated=False,
            features_json=json.dumps(features), contributions_json="[]",
        )
        row_unknown = BankruptcyAssessment(
            user_id=user_id, display_name="Unknown Version Filing", report_year=2018, target_year=2019,
            market="US", input_unit="dataset_native", model_version="bk-unregistered",
            artifact_sha256="c" * 64, score=0.25, prediction=True, threshold_used=0.059,
            altman_z=1.5, altman_zone="distress", calibrated=False,
            features_json=json.dumps(features), contributions_json="[]",
        )
        session.add_all([row_v1, row_unknown])
        session.flush()
        v1_id, unknown_id = row_v1.id, row_unknown.id

    # Active bankruptcy model artifact is missing/down, yet saved assessments still export!
    r1 = client.post(f"{REPORTS}/bankruptcy/{v1_id}", headers=analyst)
    assert r1.status_code == 201, r1.text
    pdf1 = " ".join(page.extract_text() for page in PdfReader(BytesIO(
        client.get(r1.json()["download_url"], headers=analyst).content
    )).pages)
    assert "bk-v1" in pdf1
    assert "0,111" in pdf1
    assert "0,999" not in pdf1

    r2 = client.post(f"{REPORTS}/bankruptcy/{unknown_id}", headers=analyst)
    assert r2.status_code == 201, r2.text
    pdf2 = " ".join(page.extract_text() for page in PdfReader(BytesIO(
        client.get(r2.json()["download_url"], headers=analyst).content
    )).pages)
    assert "bk-unregistered" in pdf2
    assert "0,999" not in pdf2

    # Direct PDF rendering check for data_warnings
    with client.app.state.session_factory() as session:
        detail = assessment_detail(session.get(BankruptcyAssessment, v1_id))
    out_path = client.app.state.settings.reports_storage_path / "warnings-check.pdf"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    write_bankruptcy_pdf(
        out_path, detail, None, datetime(2026, 1, 1),
        data_warnings=["Tài sản ngắn hạn (X1) nằm ngoài khoảng giá trị quan sát trong tập huấn luyện."],
    )
    warn_text = " ".join(page.extract_text() for page in PdfReader(out_path).pages)
    assert "nằm ngoài khoảng giá trị quan sát trong tập huấn luyện" in warn_text
