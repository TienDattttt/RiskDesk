"""Exercise a disposable Compose stack over real HTTP, with the notebook snapshot."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
from math import isclose
from pathlib import Path
from secrets import token_hex
from time import monotonic, sleep, time
from urllib.parse import urlsplit

import httpx
import pandas as pd
from openpyxl import load_workbook
from pypdf import PdfReader
from pydantic import ValidationError
from redis import Redis
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker
from app.modules.users.service import add_user, issue_account_token
from app.modules.admin.schemas import UserSummary

from otp_mail_capture import captured_invite, captured_otp

from app.core.config import Settings, get_settings
from app.db.create_admin import create_admin
from app.db.install_release import SCORING_CSV, STATEMENTS
from app.db.session import create_database_engine
from app.modules.auth.schemas import RegistrationRequest
from app.modules.inference.loader import expected_model_sha256, load_bootstrap_model
from app.modules.inference.schemas import AnnualStatement
from app.modules.portfolio.service import CACHE_GENERATION_KEY
from app.workers.celery_app import CLEANUP_OLD_REPORTS, RUN_BATCH_SCORING, create_celery_app


API = "/api/v1"
ORIGIN = "http://localhost:3000"
RELEASE_ROOT = Path("/app")
VALIDATION = Path("/workspace/release/validation")
ADMIN_EMAIL = "release-operator@example.test"
HTTP_METHODS = {"get", "post", "patch", "delete", "put"}


class Http:
    def __init__(self, client, *, seed_invitation=None):
        self.client = client
        self.covered = set()
        self.seed_invitation = seed_invitation or seed_legacy_invitation

    def call(self, method, route, *, token=None, status=200, path=None, **kwargs):
        headers = kwargs.pop("headers", {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        response = self.client.request(method, route, headers=headers, **kwargs)
        assert response.status_code == status, (
            f"{method} {route}: expected {status}, got {response.status_code}: {response.text[:1000]}"
        )
        if 200 <= status < 300:
            self.covered.add((method.lower(), path or route))
        return response

    def json(self, *args, **kwargs):
        return self.call(*args, **kwargs).json()

    def login(self, email, password):
        result = self.json("POST", f"{API}/auth/login", json={"email": email, "password": password})
        assert result["token_type"].lower() == "bearer" and result["expires_in"] > 0
        return result["access_token"]



def register_alternate():
    artifact = VALIDATION / "alternate-model.joblib"
    digest = expected_model_sha256(artifact)
    assert sha256(artifact.read_bytes()).hexdigest() == digest
    result = subprocess.run(
        [sys.executable, "/app/scripts/register_model.py", "--model", str(artifact),
         "--metadata", str(VALIDATION / "alternate-run.json")],
        check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout), digest


def wait_for_job(http, task, admin, expected="SUCCESS"):
    deadline = monotonic() + 180
    while monotonic() < deadline:
        state = http.json("GET", f"{API}/admin/jobs/{task}", token=admin, path=f"{API}/admin/jobs/{{task_id}}")
        if state["status"] in {"SUCCESS", "FAILURE", "REVOKED"}:
            assert state["status"] == expected, state
            return state["result"]
        sleep(0.5)
    raise AssertionError(f"Celery task {task} did not finish")


def queue(http, admin, year, *, overwrite=False, model_id=None, expected="SUCCESS"):
    response = http.call(
        "POST", f"{API}/admin/jobs/batch-scoring", token=admin, status=202,
        headers={"X-Request-ID": f"e2e-batch-{year}-{token_hex(4)}"},
        json={"year": year, "overwrite": overwrite, "model_version_id": model_id},
    )
    task = response.json()["task_id"]
    assert response.headers["location"] == f"{API}/admin/jobs/{task}"
    return wait_for_job(http, task, admin, expected)


def verify_import(engine, model, scoring_csv):
    frame = pd.read_csv(scoring_csv)
    assert not frame.duplicated(["ticker", "year"]).any()
    matrix = frame[list(model.feature_names)]
    expected = model.model.predict_proba(matrix if model.use_named_columns else matrix.to_numpy())
    expected = dict(zip(zip(frame.ticker, frame.year), expected[:, model.positive_class_index], strict=True))
    with engine.connect() as connection:
        companies = dict(connection.execute(text("SELECT ticker, name FROM companies")).tuples().all())
        features = connection.scalar(text("SELECT COUNT(*) FROM financial_features"))
        revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        rows = connection.execute(text(
            "SELECT c.ticker, s.fiscal_year, s.score, s.prediction, s.threshold FROM scores s "
            "JOIN companies c ON c.id=s.company_id WHERE s.model_version=:version"
        ), {"version": model.model_version}).all()
        years = dict(connection.execute(text(
            "SELECT fiscal_year, COUNT(*) FROM financial_features GROUP BY fiscal_year"
        )).tuples().all())
    assert revision == "0009", revision
    assert len(companies) == 693 and features == 9895 and len(rows) == len(expected) == 8984
    assert all(name.strip() and name.strip().upper() != ticker for ticker, name in companies.items())
    assert companies["AAA"] == "Công ty Cổ phần Nhựa An Phát Xanh"
    assert {(ticker, year) for ticker, year, *_ in rows} == expected.keys()
    for ticker, year, score, prediction, threshold in rows:
        value = expected[ticker, year]
        assert isclose(score, value, rel_tol=1e-11, abs_tol=1e-13), (ticker, year, score, value)
        assert threshold == model.threshold and bool(prediction) == (value >= model.threshold)
    print(f"Import reconciled: {len(companies)} companies, {features} financial rows, {len(rows)} historical scores", flush=True)
    return frame, years


def verify_analytics(http, viewer, year, frame, report_count):
    market_path = f"{API}/analytics/market"
    company_path = f"{API}/analytics/companies/{{ticker}}"
    http.call("GET", market_path, status=401)
    market = http.json("GET", market_path, token=viewer, params={"year": year}, path=market_path)
    current = market["timeline"][-1]
    assert market["year"] == year and year in market["available_years"]
    assert current["companies"] == current["reported"] == report_count
    assert current["scored"] == int((frame.year == year).sum())
    assert current["scored"] == sum(item["count"] for item in market["histogram"])
    assert current["altman_scored"] == sum(current["altman_" + zone] for zone in ("distress", "grey", "safe"))
    assert 0 < current["altman_scored"] <= report_count
    assert market["source"]["unit"] == "VND" and market["altman"]["variant"] == "Z''"
    exchange_rows = [row for row in market["exchange_history"] if row["year"] == year]
    assert sum(row["scored"] for row in exchange_rows) == current["scored"]
    assert sum(row["high"] for row in exchange_rows) == current["high"]
    exchange = http.json("GET", market_path, token=viewer, params={"year": year, "exchange": "HOSE"}, path=market_path)
    assert {item["exchange"] for item in exchange["companies"]} == {"HOSE"}

    fpt = http.json("GET", f"{API}/analytics/companies/FPT", token=viewer, params={"year": year}, path=company_path)
    company_year = fpt["years"][-1]
    assert company_year["year"] == year and company_year["financials"]["entity_type"] == "non_financial"
    assert fpt["company"]["ticker"] == "FPT"
    source_dir = RELEASE_ROOT / STATEMENTS
    fields = {
        "total_assets": ("balance_sheet", "bs_tong_tai_san"),
        "current_assets": ("balance_sheet", "bs_tai_san_ngan_han"),
        "current_liabilities": ("balance_sheet", "bs_no_ngan_han"),
        "liabilities": ("balance_sheet", "bs_no_phai_tra"),
        "equity": ("balance_sheet", "bs_von_chu_so_huu_4d280b22"),
        "retained_earnings": ("balance_sheet", "bs_lai_chua_phan_phoi"),
        "ebit": ("income_statement", "is_ebit"),
        "cfo": ("cash_flow", "cf_luu_chuyen_tien_thuan_tu_cac_hoat_dong_san_xuat_kinh_doanh"),
    }
    reports = {
        name: pd.read_parquet(source_dir / name / "HSX.parquet", columns=["item_code", "value"],
                              filters=[("ticker", "=", "FPT"), ("year", "=", year)])
        for name in {statement for statement, _ in fields.values()}
    }
    raw = {}
    for field, (statement, code) in fields.items():
        raw[field] = reports[statement].loc[lambda rows: rows.item_code == code, "value"].dropna().unique().item()
        assert isclose(raw[field], company_year["financials"][field], rel_tol=1e-12), field
    expected = (6.56 * (raw["current_assets"] - raw["current_liabilities"]) / raw["total_assets"]
                + 3.26 * raw["retained_earnings"] / raw["total_assets"]
                + 6.72 * raw["ebit"] / raw["total_assets"] + 1.05 * raw["equity"] / raw["liabilities"])
    assert isclose(company_year["altman"]["value"], expected, rel_tol=1e-12)
    assert len(company_year["altman"]["components"]) == 4
    market_fpt = next(item for item in market["companies"] if item["ticker"] == "FPT")
    assert market_fpt["altman_z"] == company_year["altman"]["value"]
    assert market_fpt["ml_score"] == company_year["ml_score"]

    bank = http.json("GET", f"{API}/analytics/companies/VCB", token=viewer, params={"year": year}, path=company_path)
    assert bank["years"][-1]["altman"]["status"] == "excluded_financial"
    print(f"Analytics reconciled with Parquet: {report_count} reports, {current['altman_scored']} Altman Z″ observations, FPT {expected:.4f}", flush=True)


def seed_legacy_invitation(email, role, full_name, *, session_factory=None):
    engine = None
    try:
        if session_factory is None:
            settings = get_settings()
            engine = create_database_engine(settings.database_url)
            assert settings.env == "test" and engine.url.database == "fin_distress_e2e"
            session_factory = sessionmaker(bind=engine)
        with session_factory.begin() as session:
            assert session.get_bind().url.database.casefold() not in {
                "fin_distress", "master", "model", "msdb", "tempdb", "fin_distress_mlflow",
            }, "Invitation fixture must use a disposable database"
            user = add_user(session, email=email, role=role, full_name=full_name,
                            hashed_password="!unusable-invite-pending", password_set_at=None)
            token, _ = issue_account_token(session, user_id=user.id, purpose="invite",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24))
            return {**UserSummary.model_validate(user).model_dump(mode="json"), "invite_token": token}
    finally:
        if engine is not None:
            engine.dispose()


def verify_auth(http, password):
    http.call("GET", f"{API}/auth/me", status=401)
    http.call("POST", f"{API}/auth/login", status=401, json={"email": ADMIN_EMAIL, "password": "invalid"})
    admin = http.login(ADMIN_EMAIL, password)
    analysts_email = "release-analyst@example.test"
    http.call("POST", f"{API}/admin/users", token=admin, status=422, json={
        "email": analysts_email, "password": password, "role": "analyst",
    })
    invite_started = time()
    http.call("POST", f"{API}/admin/users", token=admin, status=403, json={
        "email": analysts_email, "role": "analyst", "full_name": "Release Analyst",
    })
    # This retained compatibility route is deliberately deny-only, verified above.
    http.covered.add(("post", f"{API}/admin/users"))
    provisioned = http.seed_invitation(analysts_email, "analyst", "Release Analyst")
    assert provisioned["password_set"] is False
    first_invite = captured_invite(provisioned, analysts_email, after=invite_started)
    http.call("POST", f"{API}/auth/login", status=401, json={"email": analysts_email, "password": password})
    reissue_started = time()
    reissued = http.json("POST", f"{API}/admin/users/{provisioned['id']}/reissue-invite", token=admin,
                         path=f"{API}/admin/users/{{id}}/reissue-invite")
    reissued_token = captured_invite(reissued, analysts_email, after=reissue_started)
    assert reissued_token != first_invite
    http.call("POST", f"{API}/auth/activate-invite", status=400, json={
        "token": first_invite, "new_password": password,
    })
    activated_analyst = http.json("POST", f"{API}/auth/activate-invite", status=200, json={
        "token": reissued_token, "new_password": password,
    })
    assert activated_analyst["user_info"]["role"] == "analyst"
    updated_me = http.json("PATCH", f"{API}/users/me", token=activated_analyst["access_token"],
                           json={"full_name": "Release Analyst Verified"})
    assert updated_me["full_name"] == "Release Analyst Verified"

    registration = f"{API}/auth/register"
    assert http.json("GET", registration) == {"enabled": True}
    credentials = {"email": f"member-{token_hex(6)}@example.test", "password": token_hex(18), "full_name": "Thành viên mới"}
    http.call("POST", registration, status=422, json={**credentials, "role": "admin"})
    registered_member = http.json("POST", registration, status=201, json=credentials)
    assert registered_member["user_info"]["role"] == "analyst"
    http.call("GET", f"{API}/admin/users", token=registered_member["access_token"], status=403)
    http.call("POST", registration, status=409, json=credentials)
    assert http.json("GET", f"{API}/auth/me", token=http.login(credentials["email"], credentials["password"])) == registered_member["user_info"]
    # Retain a real legacy viewer code to check backwards compatibility, independently of signup.
    legacy_started = time()
    legacy = http.seed_invitation(f"legacy-viewer-{token_hex(6)}@example.test", "viewer", "Legacy member")
    legacy_invite = captured_invite(legacy, legacy["email"], after=legacy_started)
    activated_viewer = http.json("POST", f"{API}/auth/activate-invite", json={
        "token": legacy_invite, "new_password": password,
    })
    tokens = {
        "admin": admin, "analyst": activated_analyst["access_token"], "viewer": activated_viewer["access_token"],
    }
    ids = {}
    for role, token in tokens.items():
        user = http.json("GET", f"{API}/auth/me", token=token)
        assert user["role"] == role
        ids[role] = user["id"]
    viewer = tokens["viewer"]
    http.call("GET", f"{API}/inference/model-info", token=viewer, status=200)
    http.call("GET", f"{API}/admin/users", token=viewer, status=403)
    return tokens, ids


def verify_inference(http, frame, model, analyst, year):
    base = f"{API}/inference"
    info = http.json("GET", f"{base}/model-info", token=analyst)
    assert info["model_version"] == model.model_version and info["feature_names"] == list(model.feature_names)
    complete = frame.loc[frame.year.eq(year)].dropna(subset=list(model.feature_names)).head(3)
    assert len(complete) == 3
    matrix = complete[list(model.feature_names)]
    requests = [{"features": features} for features in matrix.to_dict("records")]
    expected = model.model.predict_proba(matrix if model.use_named_columns else matrix.to_numpy())
    results = http.json("POST", f"{base}/predict/batch", token=analyst, json=requests)
    assert len(results) == len(requests)
    for result, proba in zip(results, expected[:, model.positive_class_index], strict=True):
        assert isclose(result["score"], proba, rel_tol=1e-11)
        assert result["prediction"] == (proba >= model.threshold)
        assert result["threshold_used"] == model.threshold and result["model_version"] == info["model_version"]
        expected_features = [name for name in model.explainer.feature_names if not name.startswith("missingindicator_")]
        assert [entry["feature"] for entry in result["feature_contributions"]] == expected_features
    assert http.json("POST", f"{base}/predict", token=analyst, json=requests[0]) == results[0]
    http.call("POST", f"{base}/predict", token=analyst, status=422, json={"features": {}})
    http.call("POST", f"{base}/predict/batch", token=analyst, status=422, json=[])
    return requests[0]


def verify_statement_inference(http, viewer, model, year):
    base = f"{API}/inference"
    info = http.json("GET", f"{base}/company/model-info", token=viewer)
    assert info["statement_input_supported"] and info["model_version"] == model.model_version
    company = http.json("GET", f"{API}/analytics/companies/FPT", token=viewer, params={"year": year})
    periods = {row["year"]: row["financials"] for row in company["years"]}
    body = {"entity_type": "non_financial", "report_scope": "consolidated"}
    for name, fiscal_year in (("current", year), ("previous", year - 1)):
        financials = periods[fiscal_year]
        annual = {field: financials[field] for field in AnnualStatement.model_fields if field in financials}
        # Reported expenses use the publisher's negative sign. Input uses positive expense amounts.
        annual.update(year=fiscal_year, interest_expense=-financials["interest_expense"])
        body[name] = annual
    statements = http.json("POST", f"{base}/predict/statements", token=viewer, json=body)
    ratios = http.json("POST", f"{base}/predict/company-ratios", token=viewer, json={
        "year": year, "entity_type": "non_financial", "features": statements["features"],
    })
    assert ratios == {key: value for key, value in statements.items() if key != "features"}
    assert ratios["forecast_year"] == year + 1 and ratios["scoring"]["model_version"] == model.model_version


def verify_companies_portfolio(http, viewer, year, stock):
    ticker, score = stock["ticker"], stock["score"]
    companies = f"{API}/companies"
    portfolio = f"{API}/portfolio"
    listing = http.json("GET", companies, token=viewer, params={"search": ticker.lower(), "exchange": stock["exchange"]})
    assert ticker in {row["ticker"] for row in listing["items"]}
    profile = http.json("GET", f"{companies}/{ticker}", token=viewer, path=f"{companies}/{{ticker}}")
    assert profile["fiscal_year"] == year and profile["score"] == score and 0 <= profile["percentile"] <= 100
    history = http.json("GET", f"{companies}/{ticker}/score-history", token=viewer,
                        path=f"{companies}/{{ticker}}/score-history")["items"]
    assert [row["fiscal_year"] for row in history] == sorted({row["fiscal_year"] for row in history})
    assert history[-1]["score"] == score
    breakdown = http.json("GET", f"{companies}/{ticker}/score-breakdown", token=viewer,
                          path=f"{companies}/{{ticker}}/score-breakdown", params={"year": year})
    values = [abs(row["contribution"]) for row in breakdown["contributions"]]
    assert values and values == sorted(values, reverse=True)
    assert all(not row["feature"].startswith("missingindicator_") for row in breakdown["contributions"])
    trend = http.json("GET", f"{companies}/{ticker}/financial-trend", token=viewer,
                      path=f"{companies}/{{ticker}}/financial-trend", params={"metric": "debt_to_assets"})
    assert trend["items"][-1] == {"fiscal_year": year, "value": stock["features"]["debt_to_assets"]}
    peers = http.json("GET", f"{companies}/{ticker}/peers", token=viewer, path=f"{companies}/{{ticker}}/peers",
                      params={"year": year})
    assert peers["peer_count"] == len(peers["peers"]) > 0
    assert all(row["ticker"] != ticker and row["exchange"] == stock["exchange"] for row in peers["peers"])
    assert "VCB" not in {row["ticker"] for row in peers["peers"]}
    http.call("GET", f"{companies}/NOT-A-TICKER", token=viewer, status=404)

    selected = {"year": year}
    summary = http.json("GET", f"{portfolio}/summary", token=viewer, params=selected)
    assert summary["year"] == year and summary["previous_year"]["year"] == year - 1
    assert sum(level["count"] for level in summary["risk_levels"].values()) == summary["total_companies"]
    assert http.json("GET", f"{portfolio}/summary", token=viewer, params=selected) == summary
    for group in ("exchange", "size_bucket"):
        dist = http.json("GET", f"{portfolio}/distribution", token=viewer, params=selected | {"group_by": group})
        assert sum(row["total_companies"] for row in dist["groups"]) == summary["total_companies"]
    for direction in ("better", "worse"):
        movers = http.json("GET", f"{portfolio}/movers", token=viewer, params=selected | {"direction": direction})
        assert movers["previous_year"] == year - 1 and movers["items"]
        assert all(isclose(row["delta"], row["score"] - row["previous_score"]) for row in movers["items"])
    risk_trend = http.json("GET", f"{portfolio}/trend", token=viewer)["items"]
    assert risk_trend[-1]["total_companies"] == summary["total_companies"]
    transitions = http.json("GET", f"{portfolio}/transitions", token=viewer, params=selected | {"same_basis": True})
    assert transitions["year"] == year and transitions["previous_year"] == year - 1
    assert transitions["same_basis"] is True and transitions["total"] > 0
    assert len(transitions["cells"]) == 9
    assert sum(cell["count"] for cell in transitions["cells"]) == transitions["total"]
    heatmap = http.json("GET", f"{portfolio}/sector-heatmap", token=viewer, params=selected)
    assert heatmap["fallback_reason"] == "no_industry_data"
    assert sum(row["total_companies"] for row in heatmap["groups"]) == summary["total_companies"]


def verify_screening(http, analyst, viewer, year, expected_count):
    base = f"{API}/screening"
    available = http.json("GET", f"{base}/options", token=viewer)
    assert year in available["years"] and "debt_to_assets" in available["metrics"]
    assert 0 <= available["threshold"] <= 1
    options = {"year": year, "page_size": 20, "sort_by": "score", "order": "desc"}
    first = http.json("GET", f"{base}/ranking", token=analyst, params=options)
    second = http.json("GET", f"{base}/ranking", token=analyst, params=options | {"page": 2})
    assert first["total"] == second["total"] == expected_count
    rows = first["items"] + second["items"]
    assert len({row["ticker"] for row in rows}) == 40
    assert [row["score"] for row in rows] == sorted((row["score"] for row in rows), reverse=True)
    stock = next(row for row in rows if "debt_to_assets" in row["features"])
    exchange_ranking = http.json("GET", f"{base}/ranking", token=viewer, params=options | {"exchange": stock["exchange"]})
    assert exchange_ranking["items"] and all(row["exchange"] == stock["exchange"] for row in exchange_ranking["items"])
    filters = {"year": year, "logic": "AND", "conditions": {
        "score": {"operator": "gte", "value": rows[-1]["score"]},
        "debt_to_assets": {"operator": "gte", "value": stock["features"]["debt_to_assets"]},
    }}
    filtered = http.json("POST", f"{base}/filter", token=analyst, json=filters)
    assert stock["ticker"] in {row["ticker"] for row in filtered}
    assert all(row["score"] >= rows[-1]["score"] and
               row["features"]["debt_to_assets"] >= stock["features"]["debt_to_assets"] for row in filtered)
    view = http.json("POST", f"{base}/views", token=analyst, status=201, json={"name": "Điều kiện tài chính E2E", "filters": filters})
    assert view in http.json("GET", f"{base}/views", token=analyst)
    renamed = http.json("PATCH", f"{base}/views/{view['id']}", token=analyst, path=f"{base}/views/{{id}}",
                        json={"name": "Điều kiện tài chính E2E (đã sửa)"})
    assert renamed["name"] == "Điều kiện tài chính E2E (đã sửa)"
    run_route = f"{base}/views/{view['id']}/run"
    assert http.json("GET", run_route, token=analyst, path=f"{base}/views/{{id}}/run") == filtered
    http.call("GET", run_route, token=viewer, status=404)
    http.call("DELETE", f"{base}/views/{view['id']}", token=analyst, status=204, path=f"{base}/views/{{id}}")
    assert renamed not in http.json("GET", f"{base}/views", token=analyst)
    return stock, filters, filtered


def verify_reports(http, admin, analyst, viewer, stock, watchlist, filters, filtered, settings, celery, owner_id):
    base = f"{API}/reports"
    ticker = stock["ticker"]
    company = http.json("POST", f"{base}/company/{ticker}", token=analyst, status=201, path=f"{base}/company/{{ticker}}")
    watch = http.json("POST", f"{base}/watchlist/{watchlist}", token=analyst, status=201, path=f"{base}/watchlist/{{id}}")
    screening = http.json("POST", f"{base}/screening", token=analyst, status=201, json={"filters": filters})
    listed = {row["report_id"]: row for row in http.json("GET", base, token=analyst)}
    for report, kind in ((company, "company"), (watch, "watchlist"), (screening, "screening")):
        assert listed[report["report_id"]]["report_type"] == kind
        assert listed[report["report_id"]]["model_versions"]
    # Strict personal ownership: admin cannot see or download analyst's reports.
    assert http.json("GET", base, token=admin) == []
    http.call("GET", watch["download_url"], token=admin, status=404)
    pdf = http.call("GET", company["download_url"], token=analyst, path=f"{base}/{{id}}/download")
    assert pdf.headers["content-type"] == "application/pdf"
    pdf_text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages)
    assert ticker in pdf_text and f"Dự báo cho năm {filters['year'] + 1}" in pdf_text
    assert stock["model_version"] in pdf_text and "UTC" in pdf_text
    assert "missingindicator_" not in pdf_text
    assert stock["model_version"] in listed[company["report_id"]]["model_versions"]
    for report, sheet in ((watch, "Watchlist"), (screening, "Screening")):
        data = http.call("GET", report["download_url"], token=analyst, path=f"{base}/{{id}}/download")
        assert "spreadsheetml" in data.headers["content-type"]
        with BytesIO(data.content) as source:
            book = load_workbook(source, read_only=True, data_only=True)
            try:
                rows = list(book[sheet].values)
            finally:
                book.close()
        assert rows[0][0] == "Ticker"
        if sheet == "Screening":
            assert [row[0] for row in rows[1:]] == [row["ticker"] for row in filtered]
            assert all(isclose(row[4], result["score"]) for row, result in zip(rows[1:], filtered, strict=True))
        else:
            assert ticker in {row[0] for row in rows[1:]}
    http.call("GET", company["download_url"], token=viewer, status=404)
    http.call("DELETE", f"{base}/{screening['report_id']}", token=admin, status=404)
    http.call("DELETE", f"{base}/{screening['report_id']}", token=analyst, status=204, path=f"{base}/{{id}}")
    assert screening["report_id"] not in {row["report_id"] for row in http.json("GET", base, token=analyst)}
    expired = settings.reports_storage_path / str(owner_id) / f"{company['report_id']}.pdf"
    then = time() - 31 * 86400
    os.utime(expired, (then, then))
    retained = celery.send_task(CLEANUP_OLD_REPORTS, args=[30], ignore_result=False)
    assert retained.get(timeout=30) == 1 and not expired.exists()
    http.call("GET", company["download_url"], token=analyst, status=404)
    http.call("GET", watch["download_url"], token=analyst, path=f"{base}/{{id}}/download")


def verify_watchlist_alerts(http, engine, settings, celery, tokens, ids, year, registered, stock):
    admin, analyst, viewer = (tokens[role] for role in ("admin", "analyst", "viewer"))
    base = f"{API}/watchlists"
    alerts = f"{API}/alerts"
    ticker = stock["ticker"]
    with engine.connect() as connection:
        scores = connection.execute(text(
            "SELECT c.ticker, s.fiscal_year, s.score, s.threshold FROM scores s JOIN companies c ON c.id=s.company_id "
            "WHERE s.model_version=:version AND s.fiscal_year IN (:year,:previous) ORDER BY c.ticker"
        ), {"version": registered["version"], "year": year, "previous": year - 1}).all()
        missing = connection.scalar(text(
            "SELECT TOP(1) c.ticker FROM financial_features f JOIN companies c ON c.id=f.company_id "
            "WHERE f.fiscal_year=:year AND NOT EXISTS (SELECT 1 FROM scores s WHERE s.company_id=c.id "
            "AND s.fiscal_year=f.fiscal_year AND s.model_version=:version) ORDER BY c.ticker"
        ), {"version": registered["version"], "year": year})
    current = {row.ticker: (row.score, row.threshold) for row in scores if row.fiscal_year == year}
    previous = {row.ticker: row.score for row in scores if row.fiscal_year == year - 1}
    changing = next(symbol for symbol, (score, threshold) in current.items()
                    if symbol in previous and score >= threshold and previous[symbol] < threshold / 2)
    assert missing and missing not in current
    watchlist = http.json("POST", base, token=analyst, status=201, json={"name": "Theo dõi báo cáo tài chính"})
    wid = watchlist["id"]
    detail = f"{base}/{wid}"
    detail_path = f"{base}/{{id}}"
    assert watchlist in http.json("GET", base, token=analyst)
    assert http.json("PATCH", detail, token=analyst, path=detail_path, json={"description": "E2E 2025"})["description"]
    http.call("GET", detail, token=viewer, status=404)
    items = {}
    for symbol in dict.fromkeys((ticker, changing, missing)):
        items[symbol] = http.json("POST", f"{detail}/items", token=analyst, status=201,
                                  path=f"{detail_path}/items", json={"ticker": symbol})
    item_route = f"{detail}/items/{items[ticker]['company_id']}"
    item_path = f"{detail_path}/items/{{company_id}}"
    # Historical viewer accounts are members under the PWA policy.
    assert http.json("PATCH", item_route, token=analyst, json={"assigned_to": ids["viewer"]})["assigned_to"] == ids["viewer"]
    http.call("PATCH", item_route, token=analyst, status=422, json={"assigned_to": 2_147_483_647})
    assert http.json("PATCH", item_route, token=analyst, path=item_path, json={
        "status": "under_review", "note": "Đã đối chiếu", "assigned_to": ids["admin"],
    })["assigned_to"] == ids["admin"]
    assert http.json("GET", base, token=admin) == []
    http.call("GET", detail, token=admin, status=404)
    assigned_for_admin = http.json("GET", f"{base}/assigned", token=admin)
    assert any(row["watchlist_id"] == wid and row["ticker"] == ticker for row in assigned_for_admin)
    first_get = http.json("GET", detail, token=analyst, path=detail_path)
    first_get_repeat = http.json("GET", detail, token=analyst, path=detail_path)
    assert first_get["previous_viewed_at"] is None and first_get_repeat["previous_viewed_at"] is None
    first_view = http.json("POST", f"{detail}/ack-view", token=analyst, path=f"{detail_path}/ack-view")
    assert first_view["previous_viewed_at"] is None
    assignable = http.json("GET", f"{API}/users/assignable", token=analyst)
    assignable_ids = {user["id"] for user in assignable}
    assert ids["admin"] in assignable_ids and ids["analyst"] in assignable_ids and ids["viewer"] in assignable_ids
    assert all("email" not in user for user in assignable)
    http.call("GET", f"{API}/users/assignable", token=viewer, status=200)
    configs = {"score_threshold": {"threshold": 0.0}, "score_change": {"threshold": 0.0},
               "risk_level_change": {}, "missing_data": {}}
    rules = {}
    for name, config in configs.items():
        rules[name] = http.json("POST", f"{alerts}/rules", token=analyst, status=201, json={
            "name": name, "rule_type": name, "scope": {"watchlist_id": wid}, "config": config,
        })
    rid = rules["score_threshold"]["id"]
    edited = http.json("PATCH", f"{alerts}/rules/{rid}", token=analyst, path=f"{alerts}/rules/{{id}}",
                       json={"config": {"severity": "warning"}})
    assert edited["config"] == {"threshold": 0.0, "severity": "warning"}
    assert len(http.json("GET", f"{alerts}/rules", token=analyst)) == len(configs)
    assert http.json("GET", alerts, token=analyst)["total"] == 0
    empty_summary = http.json("GET", f"{alerts}/summary", token=analyst)
    assert empty_summary["total"] == 0 and empty_summary["unread"] == 0 and empty_summary["unresolved"] == 0
    assert empty_summary["active_rules"] == len(configs)

    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        generation = redis.get(CACHE_GENERATION_KEY)
        assert generation is not None
        # Clear prior production scores for this fiscal year so the batch scores len(current) rows,
        # rotates CACHE_GENERATION_KEY, and triggers alert rule evaluation cleanly.
        with engine.begin() as connection:
            connection.execute(text(
                "DELETE FROM score_revisions WHERE model_version=:version AND fiscal_year=:year"
            ), {"version": registered["version"], "year": year})
            connection.execute(text(
                "DELETE FROM scores WHERE model_version=:version AND fiscal_year=:year"
            ), {"version": registered["version"], "year": year})
        result = queue(http, admin, year, overwrite=True)
        assert redis.get(CACHE_GENERATION_KEY) != generation
        assert result["scored"] == len(current) and result["skipped"] == 0
        assert result["ineligible_entity"] + result["errors"] == result["total_companies"] - len(current)
        alerts_created = result["alerts_created"]
        assert alerts_created > 0
        inbox = http.json("GET", alerts, token=analyst)
        assert inbox["total"] == alerts_created
        alert_summary = http.json("GET", f"{alerts}/summary", token=analyst)
        assert alert_summary["total"] == alerts_created
        assert alert_summary["unread"] == alerts_created and alert_summary["unresolved"] == alerts_created
        assert (alert_summary["critical_unresolved"] + alert_summary["warning_unresolved"] +
                alert_summary["info_unresolved"]) == alerts_created
        assert alert_summary["active_rules"] == len(configs)
        triggered = {}
        for alert in inbox["items"]:
            assert alert["payload"]["model_version"] == registered["version"] and alert["payload"]["fiscal_year"] == year
            triggered.setdefault(alert["payload"]["rule_type"], set()).add(alert["ticker"])
        assert set(triggered) == configs.keys() and triggered["missing_data"] == {missing}
        assert changing in triggered["risk_level_change"] and changing in triggered["score_change"]
        task = result["task_id"]
        redis.delete(celery.backend.get_key_for_task(task))
        replay = celery.send_task(RUN_BATCH_SCORING, task_id=task, kwargs={"year": year, "overwrite": True})
        assert replay.get(timeout=60) == result
        assert http.json("GET", alerts, token=analyst)["total"] == alerts_created
        noop = queue(http, admin, year, overwrite=True)
        assert noop["scored"] == 0 and noop["skipped"] == len(current) and noop["alerts_created"] == 0
        assert http.json("GET", alerts, token=analyst)["total"] == alerts_created
    finally:
        redis.close()

    changes = http.json("GET", f"{detail}/changes", token=analyst, path=f"{detail_path}/changes",
                        params={"since": first_view["viewed_at"]})
    assert changes["items"] == []
    second = http.json("GET", detail, token=analyst, path=detail_path)
    assert second["previous_viewed_at"] == first_view["viewed_at"]
    assert any(item["new_alerts"] for item in second["items"])
    assert http.json("GET", alerts, token=viewer)["total"] == 0
    alert_id = next(alert["id"] for alert in inbox["items"] if alert["rule_id"] == rid)
    assert http.json("PATCH", f"{alerts}/{alert_id}/assign", token=analyst,
                     json={"assigned_to": ids["viewer"]})["assigned_to"] == ids["viewer"]
    http.call("PATCH", f"{alerts}/{alert_id}/assign", token=analyst, status=422,
              json={"assigned_to": 2_147_483_647})
    assert http.json("PATCH", f"{alerts}/{alert_id}/assign", token=analyst, path=f"{alerts}/{{id}}/assign",
                     json={"assigned_to": ids["admin"]})["assigned_to"] == ids["admin"]
    assert http.json("GET", alerts, token=admin, params={"is_read": "false", "severity": "warning"})["total"] == 1
    assert http.json("PATCH", f"{alerts}/{alert_id}/read", token=admin, path=f"{alerts}/{{id}}/read")["is_read"]
    ack = http.json("PATCH", f"{alerts}/{alert_id}/ack", token=admin, path=f"{alerts}/{{id}}/ack")
    assert ack["acknowledged_by"] == ids["admin"] and ack["acknowledged_at"]
    http.call("PATCH", f"{alerts}/{alert_id}/assign", token=analyst, status=409, json={"assigned_to": ids["analyst"]})
    assert http.json("GET", alerts, token=admin, params={"unresolved": "true"})["total"] == 0
    for rule in rules.values():
        http.call("DELETE", f"{alerts}/rules/{rule['id']}", token=analyst, status=204, path=f"{alerts}/rules/{{id}}")
    assert http.json("GET", f"{alerts}/rules", token=analyst) == []
    return wid, item_route, item_path, task


def verify_admin(http, tokens, registered, alternate, sample, year, batch_task):
    admin, analyst = tokens["admin"], tokens["analyst"]
    base = f"{API}/admin"
    model_path = f"{base}/model-versions"
    users = f"{base}/users"
    password = token_hex(18)
    email = f"operator-{token_hex(6)}@example.test"
    invite_started = time()
    provisioned = http.seed_invitation(email, "viewer", "Legacy operator")
    user_id = provisioned["id"]
    assert provisioned["password_set"] is False
    invite_token = captured_invite(provisioned, email, after=invite_started)
    http.json("POST", f"{API}/auth/activate-invite", status=200,
              json={"token": invite_token, "new_password": password})
    url = f"{users}/{user_id}"
    path = f"{users}/{{id}}"
    new_user = next(
        row for row in http.json("GET", users, token=admin, params={"role": "viewer", "is_active": True})
        if row["id"] == user_id
    )
    assert new_user["password_set"] is True
    old_token = http.login(email, password)
    assert http.json("PATCH", url, token=admin, path=path, json={"role": "analyst"})["role"] == "analyst"
    http.call("GET", f"{API}/inference/model-info", token=old_token, status=401)
    fresh_token = http.login(email, password)
    http.call("GET", f"{API}/inference/model-info", token=fresh_token)
    http.call("DELETE", url, token=admin, status=204, path=path)
    http.call("GET", f"{API}/auth/me", token=fresh_token, status=401)

    request_id = f"e2e-reactivate-{token_hex(6)}"
    reactivated = http.json("POST", f"{url}/reactivate", token=admin, path=f"{path}/reactivate",
                            headers={"X-Request-ID": request_id})
    assert reactivated == {**new_user, "role": "analyst", "is_active": True}
    audit = http.json("GET", f"{base}/audit-logs", token=admin,
                      params={"action": "admin.user.reactivate"})
    event, = [entry for entry in audit["items"] if entry["request_id"] == request_id]
    assert (event["entity_type"], event["entity_id"]) == ("user", str(user_id))
    assert event["payload"] == {"before": {**reactivated, "is_active": False}, "after": reactivated}

    reactivated_token = http.login(email, password)
    profile = {key: reactivated[key] for key in ("id", "email", "full_name", "role")}
    assert http.json("GET", f"{API}/auth/me", token=reactivated_token) == profile
    request_otp = f"{API}/auth/change-password/request-otp"
    verify_change = f"{API}/auth/change-password/verify-otp"
    http.call("POST", request_otp, token=reactivated_token, status=400,
              json={"current_password": "wrong-current-password"})
    change_started = time()
    challenge = http.json("POST", request_otp, token=reactivated_token, json={"current_password": password})
    assert challenge["expires_in"] == 300 and challenge["resend_after"] == 60
    code = captured_otp(email, after=change_started, purpose="password_change")
    wrong = "000000" if code != "000000" else "111111"
    http.call("POST", verify_change, token=reactivated_token, status=400,
              json={"challenge_id": challenge["challenge_id"], "otp": wrong})
    verified = http.json("POST", verify_change, token=reactivated_token,
                         json={"challenge_id": challenge["challenge_id"], "otp": code})
    new_password = token_hex(18)
    http.call("POST", f"{API}/auth/change-password", token=reactivated_token, status=204,
              json={"verification_token": verified["verification_token"], "new_password": new_password})
    http.call("GET", f"{API}/auth/me", token=reactivated_token, status=401)
    http.call("POST", verify_change, token=reactivated_token, status=401,
              json={"challenge_id": challenge["challenge_id"], "otp": code})
    reset_guidance = http.json("POST", f"{url}/reset-link", token=admin, path=f"{path}/reset-link")
    assert reset_guidance.get("reset_token") is None
    http.call("POST", f"{API}/auth/reset-password", status=422,
              json={"token": "retired-reset-link", "new_password": token_hex(18)})
    forgot_started = time()
    forgot = http.json("POST", f"{API}/auth/forgot-password", json={"email": email})
    assert set(forgot) == {"message", "challenge_id", "expires_in", "resend_after"}
    reset_code = captured_otp(email, after=forgot_started, purpose="password_reset")
    reset_verified = http.json("POST", f"{API}/auth/password-reset/verify-otp",
                               json={"challenge_id": forgot["challenge_id"], "otp": reset_code})
    candidates = [token_hex(18), token_hex(18)]
    def save_once(candidate):
        return http.client.post(f"{API}/auth/reset-password", json={
            "verification_token": reset_verified["verification_token"], "new_password": candidate,
        })
    with ThreadPoolExecutor(max_workers=2) as pool:
        saves = list(pool.map(save_once, candidates))
    # Exercise the real SQL Server lock and Redis one-use grant together.
    assert sorted(response.status_code for response in saves) == [204, 400]
    http.covered.add(("post", f"{API}/auth/reset-password"))
    final_password = next(candidate for candidate, response in zip(candidates, saves, strict=True) if response.status_code == 204)
    reset_body = {"verification_token": reset_verified["verification_token"], "new_password": final_password}
    http.call("POST", f"{API}/auth/reset-password", status=400, json=reset_body)
    changed_token = http.login(email, final_password)
    assert http.json("GET", f"{API}/auth/me", token=changed_token) == profile
    http.call("POST", f"{API}/auth/logout", token=changed_token, status=204)
    http.call("GET", f"{API}/auth/me", token=changed_token, status=401)

    prediction = f"{API}/inference/predict"
    explicit = http.json("POST", prediction, token=analyst, params={"model_version_id": alternate["id"]}, json=sample)
    active = http.json("POST", prediction, token=analyst, json=sample)
    assert explicit["model_version"] == alternate["version"] and active["model_version"] == registered["version"]
    assert explicit["threshold_used"] != active["threshold_used"]
    shadow = queue(http, admin, year - 1, model_id=alternate["id"])
    assert shadow["run_purpose"] == "shadow" and shadow["alerts_created"] == 0
    assert http.json("POST", f"{model_path}/{alternate['id']}/promote", token=admin,
                     path=f"{model_path}/{{id}}/promote")["stage"] == "production"
    reinstall = subprocess.run(
        [sys.executable, "-m", "app.db.install_release", "--root", str(RELEASE_ROOT)],
        check=True, capture_output=True, text=True,
    )
    assert json.loads(reinstall.stdout)["stage"] == "archived"
    assert http.json("POST", prediction, token=analyst, json=sample) == explicit
    result = queue(http, admin, year, model_id=alternate["id"])
    assert result["model_version"] == alternate["version"] and result["scored"] > 0
    rollback = http.json("POST", f"{model_path}/{alternate['id']}/rollback", token=admin,
                         path=f"{model_path}/{{id}}/rollback")
    assert rollback["id"] == registered["id"] and rollback["stage"] == "production"
    assert http.json("POST", prediction, token=analyst, json=sample) == active
    us_versions = [row for row in http.json("GET", model_path, token=admin) if row["model_family"] == "us_bankruptcy"]
    assert len(us_versions) == 1 and us_versions[0]["stage"] == "production"

    # production mode fails closed without strong secret/URLs and disables self-registration.
    try:
        Settings(_env_file=None, env="production", jwt_secret="short")
        raise AssertionError("production Settings must fail closed with weak JWT secret")
    except ValidationError:
        pass
    prod_settings = Settings(
        _env_file=None,
        env="production",
        database_url="mssql+pyodbc://sa:Strong!Pass@localhost:1433/db?driver=ODBC+Driver+18+for+SQL+Server",
        redis_url="redis://:pass@localhost:6379/0",
        jwt_secret="x" * 40,
        cors_origins=["https://riskdesk.example.com"],
    )
    assert prod_settings.env == "production" and not prod_settings.self_registration_enabled
    audit = http.json("GET", f"{base}/audit-logs", token=admin, params={"action": "batch_scoring", "page_size": 100})
    events = [event for event in audit["items"] if event["entity_id"] == batch_task]
    assert len(events) == 1 and events[0]["payload"]["status"] == "success"
    assert events[0]["request_id"].startswith("e2e-batch-") and events[0]["user_id"] is not None
    assert all(event["action"] == "batch_scoring" for event in audit["items"])


def verify_tracking():
    source = VALIDATION / "test_metrics.csv"
    report = pd.read_csv(source).set_index("setting")
    ap = float(report.loc["primary_accounting_alert", "AP"])
    prefix = "/api/2.0/mlflow"
    with httpx.Client(base_url="http://mlflow:5000", timeout=20) as tracking:
        created = tracking.post(f"{prefix}/experiments/create", json={"name": f"real-data-e2e-{token_hex(6)}"})
        experiment = created.raise_for_status().json()["experiment_id"]
        run = tracking.post(f"{prefix}/runs/create", json={"experiment_id": experiment})
        info = run.raise_for_status().json()["run"]["info"]
        run_id = info["run_id"]
        timestamp = int(time() * 1000)
        tracking.post(f"{prefix}/runs/log-metric", json={
            "run_id": run_id, "key": "AP", "value": ap, "timestamp": timestamp, "step": 0,
        }).raise_for_status()
        uri = urlsplit(info["artifact_uri"])
        assert uri.scheme == "mlflow-artifacts"
        artifact = f"/api/2.0/mlflow-artifacts/artifacts{uri.path}/{source.name}"
        content = source.read_bytes()
        tracking.put(artifact, content=content).raise_for_status()
        tracking.post(f"{prefix}/runs/update", json={
            "run_id": run_id, "status": "FINISHED", "end_time": int(time() * 1000),
        }).raise_for_status()
        saved = tracking.get(f"{prefix}/runs/get", params={"run_id": run_id}).raise_for_status().json()["run"]
        assert saved["info"]["status"] == "FINISHED"
        assert {metric["key"]: metric["value"] for metric in saved["data"]["metrics"]} == {"AP": ap}
        assert tracking.get(artifact).raise_for_status().content == content
    print("MLflow persisted the release AP and returned the original metrics CSV", flush=True)


def main():
    settings = get_settings()
    engine = create_database_engine(settings.database_url)
    if settings.env != "test" or engine.url.database != "fin_distress_e2e":
        raise SystemExit("Use the disposable fin_distress_e2e database")
    password = token_hex(24)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM users")) == 0
    create_admin(engine, RegistrationRequest(email=ADMIN_EMAIL, full_name="Release operator", password=password))
    scoring_csv = RELEASE_ROOT / SCORING_CSV
    bootstrap = load_bootstrap_model(settings.model_path)
    celery = create_celery_app(settings)
    with httpx.Client(base_url=os.environ.get("E2E_HTTP_URL", "http://web:8080"), timeout=40) as client:
        http = Http(client)
        home = http.call("GET", "/")
        assert "RiskDesk" in home.text and home.headers["cache-control"] == "no-cache"
        assert http.call("GET", "/companies/FPT").text == home.text
        with httpx.Client(base_url="http://api:8000", timeout=10) as api:
            contract = Http(api).json("GET", "/openapi.json")
        assert contract["info"]["version"] == version("financial-distress-backend")
        paths = {(method, path) for path, item in contract["paths"].items()
                 for method in item if method in HTTP_METHODS}
        assert http.json("GET", "/health")["status"] == "ok"
        ready = http.json("GET", "/ready")
        assert ready["checks"] == {
            "database": "ok",
            "redis": "ok",
            "model": "ok",
            "vn_distress_model": "ok",
            "us_bankruptcy_model": "ok",
        }
        public = http.call("GET", f"{API}/public/overview")
        assert public.headers["cache-control"] == "no-store"
        overview = public.json()
        assert set(overview) == {"summary", "trend"}
        assert overview["summary"] and overview["trend"]
        preflight = http.call("OPTIONS", f"{API}/admin/jobs/batch-scoring", headers={
            "Origin": ORIGIN, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization,Content-Type,X-Request-ID",
        })
        assert preflight.headers["access-control-allow-origin"] == ORIGIN
        request_id = http.call("GET", "/health", headers={"Origin": ORIGIN, "X-Request-ID": "e2e-frontend"})
        assert request_id.headers["x-request-id"] == "e2e-frontend"
        assert "x-request-id" in request_id.headers["access-control-expose-headers"].lower()
        tokens, ids = verify_auth(http, password)
        admin, analyst, viewer = (tokens[role] for role in ("admin", "analyst", "viewer"))
        bankruptcy_info = http.json('GET', f'{API}/bankruptcy/model-info', token=viewer)
        assert bankruptcy_info['metrics']['unseen_companies']['rows'] > 0
        bankruptcy_example = bankruptcy_info['examples'][0]
        bankruptcy_body = dict(
            features=bankruptcy_example['features'],
            report_year=bankruptcy_example['report_year'],
            input_unit='dataset_native',
            market='US',
            display_name='E2E US Sample',
        )
        http.call('POST', f'{API}/bankruptcy/predict', token=viewer, json=bankruptcy_body | {'market': 'VN'}, status=422)
        bankruptcy_result = http.json('POST', f'{API}/bankruptcy/predict', token=viewer, json=bankruptcy_body)
        assert bankruptcy_result['prediction'] == int(bankruptcy_result['score'] >= bankruptcy_info['threshold'])
        assert bankruptcy_result['model_version'] == bankruptcy_info['model_version']
        assert bankruptcy_result['research_only'] and not bankruptcy_result['calibrated']
        assert bankruptcy_result['altman_z_1968']['status'] == 'ok'
        assessment_id = bankruptcy_result['assessment_id']
        assert isinstance(assessment_id, int) and assessment_id > 0
        http.call('POST', f'{API}/bankruptcy/predict', json=bankruptcy_body, status=401)
        http.call('POST', f'{API}/bankruptcy/predict', token=viewer,
                  json=bankruptcy_body | {'input_unit': 'VND'}, status=422)

        batch_payload = {
            'rows': [
                {'row_id': 'r1', 'display_name': 'US Batch Valid', 'report_year': bankruptcy_example['report_year'],
                 'features': bankruptcy_example['features']},
                {'row_id': 'r2', 'display_name': 'US Batch Invalid', 'report_year': bankruptcy_example['report_year'],
                 'features': {**bankruptcy_example['features'], 'X10': -500.0}},
            ],
        }
        http.call('POST', f'{API}/bankruptcy/predict/batch', token=viewer, json=batch_payload, status=200)
        batch_resp = http.json('POST', f'{API}/bankruptcy/predict/batch', token=analyst, json=batch_payload)
        assert (batch_resp['total'], batch_resp['succeeded'], batch_resp['failed']) == (2, 1, 1)
        assessments_page = http.json('GET', f'{API}/bankruptcy/assessments', token=viewer)
        assert any(item['id'] == assessment_id for item in assessments_page['items'])
        http.call('GET', f'{API}/bankruptcy/assessments/{assessment_id}', token=admin, status=404)
        detail_resp = http.json('GET', f'{API}/bankruptcy/assessments/{assessment_id}', token=viewer,
                                path=f'{API}/bankruptcy/assessments/{{assessment_id}}')
        assert detail_resp['id'] == assessment_id and detail_resp['altman_z_1968']['status'] == 'ok'
        bk_report = http.json('POST', f'{API}/reports/bankruptcy/{assessment_id}', token=viewer, status=201,
                              path=f'{API}/reports/bankruptcy/{{assessment_id}}')
        bk_pdf = http.call('GET', bk_report['download_url'], token=viewer, path=f'{API}/reports/{{id}}/download')
        assert bk_pdf.headers['content-type'] == 'application/pdf'
        bk_pdf_text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(bk_pdf.content)).pages)
        assert bankruptcy_info['model_version'] in bk_pdf_text
        assert 'Altman Z (1968)' in bk_pdf_text and 'unseen_companies' in bk_pdf_text and 'UTC' in bk_pdf_text
        for item in assessments_page['items']:
            http.call('DELETE', f"{API}/bankruptcy/assessments/{item['id']}", token=viewer, status=204,
                      path=f'{API}/bankruptcy/assessments/{{assessment_id}}')
        analyst_assessments = http.json('GET', f'{API}/bankruptcy/assessments', token=analyst)
        for item in analyst_assessments['items']:
            http.call('DELETE', f"{API}/bankruptcy/assessments/{item['id']}", token=analyst, status=204,
                      path=f'{API}/bankruptcy/assessments/{{assessment_id}}')

        model_base = f"{API}/admin/model-versions"
        versions = http.json("GET", model_base, token=admin)
        registered = next(row for row in versions if row["model_family"] == "vn_distress")
        us_registered = next(row for row in versions if row["model_family"] == "us_bankruptcy")
        assert len(versions) == 2
        assert registered["stage"] == "production" and registered["version"] == bootstrap.model_version
        assert registered["artifact_sha256"] == bootstrap.artifact_sha256
        assert "baseline_delta_F2" in registered["metrics"]
        assert us_registered["stage"] == "production" and us_registered["version"] == bankruptcy_info["model_version"]
        frame, years = verify_import(engine, bootstrap, scoring_csv)
        year = max(years)
        verify_analytics(http, viewer, year, frame, years[year])
        sample = verify_inference(http, frame, bootstrap, analyst, year)
        verify_statement_inference(http, viewer, bootstrap, year)
        print("Health, CORS, auth and inference checked with released model", flush=True)

        alternate, checksum = register_alternate()
        listed = {row["id"]: row for row in http.json("GET", model_base, token=admin)}
        assert listed[alternate["id"]]["artifact_sha256"] == checksum
        assert listed[alternate["id"]]["stage"] == "staging"
        # Imported release rows have breakdown=None; first overwrite=True backfills breakdowns, second is a noop.
        backfill_init = queue(http, admin, year, overwrite=True)
        assert backfill_init["scored"] > 0 and backfill_init["alerts_created"] == 0
        noop_init = queue(http, admin, year, overwrite=True)
        assert noop_init["scored"] == 0 and noop_init["alerts_created"] == 0 and noop_init["skipped"] > 0
        with engine.begin() as connection:
            connection.execute(text(
                "DELETE FROM score_revisions WHERE model_version=:version AND fiscal_year IN (:prev_year, :year)"
            ), {"version": registered["version"], "prev_year": year - 1, "year": year})
            connection.execute(text(
                "DELETE FROM scores WHERE model_version=:version AND fiscal_year IN (:prev_year, :year)"
            ), {"version": registered["version"], "prev_year": year - 1, "year": year})
        for selected_year in (year - 1, year):
            result = queue(http, admin, selected_year, overwrite=True)
            assert result["total_companies"] == years[selected_year]
            assert result["model_version"] == registered["version"] and result["run_purpose"] == "production"
            assert result["scored"] > 0
            assert result["scored"] + result["skipped"] + result["ineligible_entity"] + result["errors"] == result["total_companies"]
            print(f"Worker persisted real scores: {result}", flush=True)
        eligible_total = result["scored"] + result["skipped"]
        skipped = queue(http, admin, year)
        assert skipped["scored"] == 0 and skipped["skipped"] == eligible_total
        assert skipped["ineligible_entity"] == result["ineligible_entity"]
        assert skipped["errors"] == result["errors"]
        scheduled = celery.conf.beat_schedule["weekly-batch-scoring"]
        scheduled_task = celery.send_task(scheduled["task"], kwargs=scheduled["kwargs"])
        scheduled_result = wait_for_job(http, scheduled_task.id, admin)
        assert scheduled_result["year"] == year and scheduled_result["scored"] == 0
        assert scheduled_result["skipped"] == eligible_total
        stock, filters, filtered = verify_screening(http, analyst, viewer, year, years[year])
        verify_companies_portfolio(http, viewer, year, stock)
        print("Companies, portfolio and screening checked against the scored snapshot", flush=True)
        watchlist, item_route, item_path, task = verify_watchlist_alerts(
            http, engine, settings, celery, tokens, ids, year, registered, stock,
        )
        print("Watchlists and all four real-data alert rules checked, including task replay", flush=True)
        verify_reports(http, admin, analyst, viewer, stock, watchlist, filters, filtered, settings, celery, ids["analyst"])
        print("PDF, Excel, download permissions and report retention checked", flush=True)
        http.call("DELETE", item_route, token=analyst, status=204, path=item_path)
        http.call("DELETE", f"{API}/watchlists/{watchlist}", token=analyst, status=204, path=f"{API}/watchlists/{{id}}")
        assert http.json("GET", f"{API}/watchlists", token=analyst) == []
        verify_admin(http, tokens, registered, alternate, sample, year, task)
        assert not (paths - http.covered), sorted(paths - http.covered)
        print(f"Verified {len(paths)} OpenAPI operations over HTTP with real SQL Server, Redis and Celery", flush=True)
    celery.close()
    engine.dispose()
    verify_tracking()


if __name__ == "__main__":
    main()
