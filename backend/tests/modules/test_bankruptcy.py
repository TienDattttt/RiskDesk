from datetime import date, datetime
from hashlib import sha256
from io import BytesIO
import json
from math import isclose
from pathlib import Path
from shutil import copytree

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import select

from app.db.base import Base
from app.db.install_release import install_bankruptcy_model
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.bankruptcy.altman_us import compute_altman_z_1968
from app.modules.bankruptcy.models import BankruptcyAssessment
from app.modules.model_versions.models import ModelVersion
from app.modules.model_versions.registry import ModelArtifactError, load_registered_bankruptcy_release
from app.modules.reporting.models import Report
from app.modules.scores.models import Score


REPO_ROOT = Path(__file__).resolve().parents[3]
RELEASE_DIR = REPO_ROOT / "release" / "bankruptcy"


@pytest.fixture
def bankruptcy_app(seeded_settings, database, tmp_path, login):
    tables = [Report.__table__]
    Base.metadata.create_all(database, tables=tables)
    storage = tmp_path / "storage" / "reports"
    settings = seeded_settings.model_copy(update={
        "bankruptcy_release_path": RELEASE_DIR,
        "reports_storage_path": storage,
    })
    try:
        with TestClient(create_app(settings)) as client:
            tokens = {role: login(client, role) for role in ("admin", "analyst", "viewer")}
            headers = {role: {"Authorization": f"Bearer {tok['access_token']}"} for role, tok in tokens.items()}
            yield client, headers, settings
    finally:
        Base.metadata.drop_all(database, tables=tables)


def _sample_payload():
    examples = json.loads((RELEASE_DIR / "examples.json").read_text(encoding="utf-8"))
    sample = examples[0]
    return {
        "display_name": "Acme US Corp",
        "report_year": sample["report_year"],
        "market": "US",
        "input_unit": "dataset_native",
        "features": dict(sample["features"]),
    }


def test_bankruptcy_request_rejects_invalid_market_and_accounting_bounds(bankruptcy_app):
    client, headers, _ = bankruptcy_app
    base = _sample_payload()
    viewer = headers["viewer"]

    invalid_cases = [
        {**base, "market": "VN"},
        {**base, "report_year": date.today().year + 1},
        {**base, "features": {**base["features"], "X10": -500.0}},
        {**base, "features": {**base["features"], "X8": -1000.0}},
        {**base, "features": {**base["features"], "X1": base["features"]["X10"] + 10.0}},
        {**base, "features": {**base["features"], "X14": base["features"]["X17"] + 10.0}},
        {**base, "features": {**base["features"], "X5": base["features"]["X1"] + 10.0}},
    ]
    for bad in invalid_cases:
        response = client.post("/api/v1/bankruptcy/predict", headers=viewer, json=bad)
        assert response.status_code == 422, response.text


def test_predict_computes_exact_altman_z_1968_persists_assessment_only_and_audits_cleanly(bankruptcy_app):
    client, headers, _ = bankruptcy_app
    payload = _sample_payload()
    analyst = headers["analyst"]

    info = client.get("/api/v1/bankruptcy/model-info", headers=analyst)
    assert info.status_code == 200, info.text
    info_body = info.json()
    assert info_body["metrics"]["unseen_companies"]["rows"] == 1299
    assert isclose(info_body["metrics"]["seen_company_overlap_ratio"], (8627 - 1299) / 8627, rel_tol=1e-9)

    response = client.post(
        "/api/v1/bankruptcy/predict",
        headers=analyst | {"X-Request-ID": "bk-us-predict-1"},
        json=payload,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["assessment_id"] is not None

    f = payload["features"]
    expected_z = (
        1.2 * (f["X1"] - f["X14"]) / f["X10"]
        + 1.4 * f["X15"] / f["X10"]
        + 3.3 * f["X12"] / f["X10"]
        + 0.6 * f["X8"] / f["X17"]
        + 1.0 * f["X9"] / f["X10"]
    )
    assert body["altman_z_1968"]["status"] == "ok"
    assert isclose(body["altman_z_1968"]["value"], expected_z, rel_tol=1e-12)
    assert len(body["altman_z_1968"]["components"]) == 5

    # Verify near_zero_liabilities flag
    thin_debt = dict(f)
    thin_debt["X17"] = 0.005 * f["X10"]
    thin_debt["X14"] = min(f["X14"], thin_debt["X17"])
    assert compute_altman_z_1968(thin_debt).flags == ["near_zero_liabilities"]

    with client.app.state.session_factory() as session:
        assessments = session.scalars(select(BankruptcyAssessment)).all()
        assert len(assessments) == 1
        assert assessments[0].id == body["assessment_id"]
        assert assessments[0].display_name == "Acme US Corp"
        assert session.scalars(select(Score)).all() == []
        logs = session.scalars(
            select(AuditLog).where(AuditLog.request_id == "bk-us-predict-1", AuditLog.action == "bankruptcy.predict")
        ).all()
        assert len(logs) == 1
        assert "X1" not in logs[0].payload
        assert str(f["X10"]) not in logs[0].payload


def test_batch_predict_enforces_200_limit_and_reports_per_row_errors(bankruptcy_app):
    client, headers, _ = bankruptcy_app
    base = _sample_payload()
    analyst = headers["analyst"]

    too_many = [
        {"row_id": f"r-{i}", "display_name": f"Co {i}", "report_year": base["report_year"], "features": base["features"]}
        for i in range(201)
    ]
    over = client.post("/api/v1/bankruptcy/predict/batch", headers=analyst, json={"rows": too_many})
    assert over.status_code == 422

    mixed = [
        {"row_id": "row-1", "display_name": "Valid One", "report_year": base["report_year"], "features": base["features"]},
        {
            "row_id": "row-2",
            "display_name": "Negative Assets",
            "report_year": base["report_year"],
            "features": {**base["features"], "X10": -500.0},
        },
        {"row_id": "row-3", "display_name": "Valid Two", "report_year": base["report_year"], "features": base["features"]},
    ]
    res = client.post("/api/v1/bankruptcy/predict/batch", headers=analyst, json={"rows": mixed})
    assert res.status_code == 200, res.text
    data = res.json()
    assert (data["total"], data["succeeded"], data["failed"]) == (3, 2, 1)
    assert [item["row_id"] for item in data["items"]] == ["row-1", "row-2", "row-3"]
    assert data["items"][0]["status"] == "ok" and data["items"][0]["result"]["assessment_id"] is not None
    assert data["items"][1]["status"] == "error" and "X10" in data["items"][1]["error"]
    assert "Traceback" not in data["items"][1]["error"]
    assert data["items"][2]["status"] == "ok" and data["items"][2]["result"]["assessment_id"] is not None


def test_assessments_pagination_rbac_and_delete(bankruptcy_app):
    client, headers, _ = bankruptcy_app
    base = _sample_payload()

    analyst_created = client.post("/api/v1/bankruptcy/predict", headers=headers["analyst"], json=base).json()
    viewer_created = client.post(
        "/api/v1/bankruptcy/predict", headers=headers["viewer"], json={**base, "display_name": "Viewer Filing"},
    ).json()
    admin_created = client.post(
        "/api/v1/bankruptcy/predict", headers=headers["admin"], json={**base, "display_name": "Admin Filing"},
    ).json()
    aid = analyst_created["assessment_id"]
    vid = viewer_created["assessment_id"]
    admid = admin_created["assessment_id"]

    viewer_list = client.get("/api/v1/bankruptcy/assessments", headers=headers["viewer"]).json()
    assert [item["id"] for item in viewer_list["items"]] == [vid]
    analyst_list = client.get("/api/v1/bankruptcy/assessments", headers=headers["analyst"]).json()
    assert [item["id"] for item in analyst_list["items"]] == [aid]
    admin_list = client.get("/api/v1/bankruptcy/assessments", headers=headers["admin"]).json()
    assert [item["id"] for item in admin_list["items"]] == [admid]

    assert client.get(f"/api/v1/bankruptcy/assessments/{aid}", headers=headers["viewer"]).status_code == 404
    assert client.get(f"/api/v1/bankruptcy/assessments/{aid}", headers=headers["admin"]).status_code == 404
    assert client.get(f"/api/v1/bankruptcy/assessments/{vid}", headers=headers["admin"]).status_code == 404
    assert client.get(f"/api/v1/bankruptcy/assessments/{admid}", headers=headers["admin"]).status_code == 200
    assert client.delete(f"/api/v1/bankruptcy/assessments/{aid}", headers=headers["viewer"]).status_code == 404
    assert client.delete(f"/api/v1/bankruptcy/assessments/{aid}", headers=headers["admin"]).status_code == 404
    assert client.delete(f"/api/v1/bankruptcy/assessments/{aid}", headers=headers["analyst"]).status_code == 204
    assert client.get(f"/api/v1/bankruptcy/assessments/{aid}", headers=headers["analyst"]).status_code == 404

    batch_payload = {
        "rows": [{"row_id": "r1", "display_name": "Batch Co", "report_year": base["report_year"], "features": base["features"]}],
    }
    # Both stored legacy member codes retain the same batch permissions as analysts.
    for role in ("viewer", "analyst"):
        assert client.post("/api/v1/bankruptcy/predict/batch", headers=headers[role], json=batch_payload).status_code == 200
    assert client.post("/api/v1/bankruptcy/predict/batch", headers=headers["admin"], json=batch_payload).status_code == 200


def test_bankruptcy_pdf_export_contains_provenance_altman_and_unseen_and_enforces_ownership(bankruptcy_app):
    client, headers, _ = bankruptcy_app
    base = _sample_payload()
    pred = client.post("/api/v1/bankruptcy/predict", headers=headers["analyst"], json=base).json()
    aid = pred["assessment_id"]

    assert client.post(f"/api/v1/reports/bankruptcy/{aid}", headers=headers["viewer"]).status_code == 404
    assert client.post(f"/api/v1/reports/bankruptcy/{aid}", headers=headers["admin"]).status_code == 404

    created = client.post(f"/api/v1/reports/bankruptcy/{aid}", headers=headers["analyst"])
    assert created.status_code == 201, created.text
    report = created.json()

    listing = client.get("/api/v1/reports", headers=headers["analyst"]).json()
    match = next(row for row in listing if row["report_id"] == report["report_id"])
    assert match["report_type"] == "bankruptcy"
    assert match["assessment_id"] == aid
    assert match["display_name"] == "Acme US Corp"
    assert match["file_available"] is True

    assert client.get(report["download_url"], headers=headers["viewer"]).status_code == 404
    assert client.get(report["download_url"], headers=headers["admin"]).status_code == 404

    pdf_resp = client.get(report["download_url"], headers=headers["analyst"])
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf_resp.content)).pages)
    assert pred["model_version"] in text
    assert "Altman Z (1968)" in text
    assert "UTC" in text
    assert "unseen_companies" in text
    assert "0,059" in text


def test_install_bankruptcy_model_registers_us_family_and_verifies_checksum(seeded_settings, database, tmp_path):
    summary = install_bankruptcy_model(database, seeded_settings, RELEASE_DIR)
    assert summary["stage"] == "production"
    with TestClient(create_app(seeded_settings)) as client:
        with client.app.state.session_factory() as session:
            row = session.scalar(select(ModelVersion).where(ModelVersion.model_family == "us_bankruptcy"))
            assert row is not None
            assert row.version == summary["model_version"]
            assert row.stage == "production"
        ready = client.get("/ready").json()
        assert ready["checks"]["us_bankruptcy_model"] == "ok"

    tampered = tmp_path / "tampered-bankruptcy"
    copytree(RELEASE_DIR, tampered)
    (tampered / "model.joblib").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="checksum"):
        install_bankruptcy_model(database, seeded_settings, tampered)


def test_bankruptcy_persists_explanation_metadata_and_data_warnings(bankruptcy_app):
    client, headers, _ = bankruptcy_app
    base = _sample_payload()
    out_of_range = {
        **base,
        "features": {**base["features"], "X10": 500000.0},
    }
    pred = client.post("/api/v1/bankruptcy/predict", headers=headers["analyst"], json=out_of_range)
    assert pred.status_code == 200, pred.text
    pred_body = pred.json()
    assert pred_body["data_warnings"]
    assert pred_body["explanation_space"] in {"log_odds", "probability"}
    assert pred_body["base_value"] is not None
    aid = pred_body["assessment_id"]

    detail = client.get(f"/api/v1/bankruptcy/assessments/{aid}", headers=headers["analyst"])
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert detail_body["base_value"] == pytest.approx(pred_body["base_value"])
    assert detail_body["explanation_space"] == pred_body["explanation_space"]
    assert detail_body["data_warnings"] == pred_body["data_warnings"]

    with client.app.state.session_factory() as session:
        row = session.get(BankruptcyAssessment, aid)
        assert row is not None
        assert row.base_value == pytest.approx(pred_body["base_value"])
        assert row.explanation_space == pred_body["explanation_space"]
        assert json.loads(row.data_warnings_json) == pred_body["data_warnings"]


def test_bankruptcy_rate_limits_and_assessment_failure_audits(bankruptcy_app):
    client, headers, _ = bankruptcy_app
    base = _sample_payload()
    analyst = headers["analyst"]

    ok_list = client.get("/api/v1/bankruptcy/assessments", headers=analyst | {"X-Request-ID": "bk-list-ok"})
    assert ok_list.status_code == 200
    missing_get = client.get("/api/v1/bankruptcy/assessments/999999", headers=analyst | {"X-Request-ID": "bk-get-404"})
    assert missing_get.status_code == 404

    with client.app.state.session_factory() as session:
        ok_logs = session.scalars(select(AuditLog).where(AuditLog.request_id == "bk-list-ok")).all()
        assert ok_logs == []
        err_logs = session.scalars(select(AuditLog).where(AuditLog.request_id == "bk-get-404")).all()
        assert len(err_logs) == 1

    no_save = {**base, "save_history": False}
    for _ in range(60):
        res = client.post("/api/v1/bankruptcy/predict", headers=analyst, json=no_save)
        assert res.status_code == 200
    limited_single = client.post("/api/v1/bankruptcy/predict", headers=analyst, json=no_save)
    assert limited_single.status_code == 429
    assert "Retry-After" in limited_single.headers

    batch_body = {
        "save_history": False,
        "rows": [{"row_id": "r1", "display_name": "Co", "report_year": base["report_year"], "features": base["features"]}],
    }
    for _ in range(10):
        res = client.post("/api/v1/bankruptcy/predict/batch", headers=analyst, json=batch_body)
        assert res.status_code == 200
    limited_batch = client.post("/api/v1/bankruptcy/predict/batch", headers=analyst, json=batch_body)
    assert limited_batch.status_code == 429
    assert "Retry-After" in limited_batch.headers


def test_bankruptcy_cross_family_and_narrowed_error_handling(seeded_settings, login, monkeypatch):
    digest = sha256(seeded_settings.model_path.read_bytes()).hexdigest()
    vn_row = ModelVersion(
        version="vn-only-v1",
        model_family="vn_distress",
        stage="production",
        artifact_path=seeded_settings.model_path.name,
        artifact_sha256=digest,
        metrics="{}",
        feature_names='["leverage","liquidity"]',
        threshold=0.7,
        trained_at=datetime(2025, 1, 1),
    )
    with pytest.raises(ModelArtifactError):
        load_registered_bankruptcy_release(vn_row, seeded_settings)

    settings = seeded_settings.model_copy(update={"bankruptcy_release_path": RELEASE_DIR})
    payload = _sample_payload()
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        analyst = {"Authorization": f"Bearer {login(client, 'analyst')['access_token']}"}

        monkeypatch.setattr("app.modules.bankruptcy.router.predict", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("artifact read error")))
        assert client.post("/api/v1/bankruptcy/predict", headers=analyst, json=payload).status_code == 503

        monkeypatch.setattr("app.modules.bankruptcy.router.predict", lambda *_args, **_kwargs: (_ for _ in ()).throw(TypeError("unexpected programmer bug")))
        assert client.post("/api/v1/bankruptcy/predict", headers=analyst, json=payload).status_code == 500
