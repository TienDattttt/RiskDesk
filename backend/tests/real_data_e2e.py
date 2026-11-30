"""Exercise a disposable Compose stack over real HTTP, with the notebook snapshot."""

import json
import os
import subprocess
import sys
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
from redis import Redis
from sqlalchemy import text

from app.core.config import get_settings
from app.db.create_admin import create_admin
from app.db.install_release import SCORING_CSV, STATEMENTS
from app.db.session import create_database_engine
from app.modules.auth.schemas import RegistrationRequest
from app.modules.inference.loader import load_model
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
    def __init__(self, client):
        self.client = client
        self.covered = set()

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
    result = subprocess.run(
        [sys.executable, "/app/scripts/register_model.py", "--model", str(artifact),
         "--metadata", str(VALIDATION / "alternate-run.json")],
        check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout), sha256(artifact.read_bytes()).hexdigest()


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
    assert revision == "0007", revision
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


def verify_auth(http, password):
    http.call("GET", f"{API}/auth/me", status=401)
    http.call("POST", f"{API}/auth/login", status=401, json={"email": ADMIN_EMAIL, "password": "invalid"})
    admin = http.login(ADMIN_EMAIL, password)
    analysts_email = "release-analyst@example.test"
    http.json("POST", f"{API}/admin/users", token=admin, status=201, json={
        "email": analysts_email, "password": password, "role": "analyst",
    })
    registration = f"{API}/auth/register"
    assert http.json("GET", registration) == {"enabled": True}
    credentials = {"email": f"viewer-{token_hex(6)}@example.test", "password": token_hex(18), "full_name": "Độc giả"}
    http.call("POST", registration, status=422, json={**credentials, "role": "admin"})
    registered_viewer = http.json("POST", registration, status=201, json=credentials)
    assert registered_viewer["user_info"]["role"] == "viewer"
    http.call("GET", f"{API}/admin/users", token=registered_viewer["access_token"], status=403)
    http.call("POST", registration, status=409, json=credentials)
    assert http.json("GET", f"{API}/auth/me", token=http.login(credentials["email"], credentials["password"])) == registered_viewer["user_info"]
    tokens = {
        "admin": admin, "analyst": http.login(analysts_email, password), "viewer": registered_viewer["access_token"],
    }
    ids = {}
    for role, token in tokens.items():
        user = http.json("GET", f"{API}/auth/me", token=token)
        assert user["role"] == role
        ids[role] = user["id"]
    viewer = tokens["viewer"]
    http.call("GET", f"{API}/inference/model-info", token=viewer, status=403)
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
        assert [entry["feature"] for entry in result["feature_contributions"]] == list(model.explainer.feature_names)
    assert http.json("POST", f"{base}/predict", token=analyst, json=requests[0]) == results[0]
    http.call("POST", f"{base}/predict", token=analyst, status=422, json={"features": {}})
    http.call("POST", f"{base}/predict/batch", token=analyst, status=400, json=[])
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
    trend = http.json("GET", f"{companies}/{ticker}/financial-trend", token=viewer,
                      path=f"{companies}/{{ticker}}/financial-trend", params={"metric": "debt_to_assets"})
    assert trend["items"][-1] == {"fiscal_year": year, "value": stock["features"]["debt_to_assets"]}
    peers = http.json("GET", f"{companies}/{ticker}/peers", token=viewer, path=f"{companies}/{{ticker}}/peers",
                      params={"year": year})
    assert peers["peer_count"] == len(peers["peers"]) > 0
    assert all(row["ticker"] != ticker and row["exchange"] == stock["exchange"] for row in peers["peers"])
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
    run_route = f"{base}/views/{view['id']}/run"
    assert http.json("GET", run_route, token=analyst, path=f"{base}/views/{{id}}/run") == filtered
    http.call("GET", run_route, token=viewer, status=404)
    http.call("DELETE", f"{base}/views/{view['id']}", token=analyst, status=204, path=f"{base}/views/{{id}}")
    assert view not in http.json("GET", f"{base}/views", token=analyst)
    return stock, filters, filtered


def verify_reports(http, analyst, viewer, stock, watchlist, filters, filtered, settings, celery, owner_id):
    base = f"{API}/reports"
    ticker = stock["ticker"]
    company = http.json("POST", f"{base}/company/{ticker}", token=analyst, status=201, path=f"{base}/company/{{ticker}}")
    watch = http.json("POST", f"{base}/watchlist/{watchlist}", token=analyst, status=201, path=f"{base}/watchlist/{{id}}")
    screening = http.json("POST", f"{base}/screening", token=analyst, status=201, json={"filters": filters})
    listed = {row["report_id"]: row for row in http.json("GET", base, token=analyst)}
    for report, kind in ((company, "company"), (watch, "watchlist"), (screening, "screening")):
        assert listed[report["report_id"]]["report_type"] == kind
        assert listed[report["report_id"]]["model_versions"]
    pdf = http.call("GET", company["download_url"], token=analyst, path=f"{base}/{{id}}/download")
    assert pdf.headers["content-type"] == "application/pdf"
    pdf_text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages)
    assert ticker in pdf_text and f"Dự báo cho năm {filters['year'] + 1}" in pdf_text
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
    assert http.json("PATCH", item_route, token=analyst, path=item_path, json={
        "status": "under_review", "note": "Đã đối chiếu", "assigned_to": ids["viewer"],
    })["assigned_to"] == ids["viewer"]
    first_view = http.json("GET", detail, token=analyst, path=detail_path)
    assert first_view["previous_viewed_at"] is None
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

    redis = Redis.from_url(settings.redis_url)
    try:
        generation = redis.get(CACHE_GENERATION_KEY)
        assert generation is not None
        result = queue(http, admin, year, overwrite=True)
        assert redis.get(CACHE_GENERATION_KEY) != generation
        assert result["scored"] == len(current) and result["skipped"] == 0
        assert result["errors"] == result["total_companies"] - len(current)
        alerts_created = result["alerts_created"]
        assert alerts_created > 0
        inbox = http.json("GET", alerts, token=analyst)
        assert inbox["total"] == alerts_created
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
    assert http.json("PATCH", f"{alerts}/{alert_id}/assign", token=analyst, path=f"{alerts}/{{id}}/assign",
                     json={"assigned_to": ids["viewer"]})["assigned_to"] == ids["viewer"]
    assert http.json("GET", alerts, token=viewer, params={"is_read": "false", "severity": "warning"})["total"] == 1
    assert http.json("PATCH", f"{alerts}/{alert_id}/read", token=viewer, path=f"{alerts}/{{id}}/read")["is_read"]
    ack = http.json("PATCH", f"{alerts}/{alert_id}/ack", token=viewer, path=f"{alerts}/{{id}}/ack")
    assert ack["acknowledged_by"] == ids["viewer"] and ack["acknowledged_at"]
    assert http.json("GET", alerts, token=viewer, params={"unresolved": "true"})["total"] == 0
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
    new_user = http.json("POST", users, token=admin, status=201,
                         json={"email": email, "password": password, "role": "viewer"})
    user_id = new_user["id"]
    url = f"{users}/{user_id}"
    path = f"{users}/{{id}}"
    assert new_user in http.json("GET", users, token=admin, params={"role": "viewer", "is_active": True})
    old_token = http.login(email, password)
    assert http.json("PATCH", url, token=admin, path=path, json={"role": "analyst"})["role"] == "analyst"
    http.call("GET", f"{API}/inference/model-info", token=old_token, status=401)
    fresh_token = http.login(email, password)
    http.call("GET", f"{API}/inference/model-info", token=fresh_token)
    http.call("DELETE", url, token=admin, status=204, path=path)
    http.call("GET", f"{API}/auth/me", token=fresh_token, status=401)

    prediction = f"{API}/inference/predict"
    explicit = http.json("POST", prediction, token=analyst, params={"model_version_id": alternate["id"]}, json=sample)
    active = http.json("POST", prediction, token=analyst, json=sample)
    assert explicit["model_version"] == alternate["version"] and active["model_version"] == registered["version"]
    assert explicit["threshold_used"] != active["threshold_used"]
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
    bootstrap = load_model(settings.model_path)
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
        assert ready["checks"] == {"database": "ok", "redis": "ok", "model": "ok"}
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
        bankruptcy_example = bankruptcy_info['examples'][0]
        bankruptcy_body = dict(features=bankruptcy_example['features'], report_year=bankruptcy_example['report_year'],
                               input_unit='dataset_native', market='VN')
        bankruptcy_result = http.json('POST', f'{API}/bankruptcy/predict', token=viewer, json=bankruptcy_body)
        assert bankruptcy_result['prediction'] == int(bankruptcy_result['score'] >= bankruptcy_info['threshold'])
        assert bankruptcy_result['model_version'] == bankruptcy_info['model_version']
        assert bankruptcy_result['research_only'] and not bankruptcy_result['calibrated']
        http.call('POST', f'{API}/bankruptcy/predict', json=bankruptcy_body, status=401)
        http.call('POST', f'{API}/bankruptcy/predict', token=viewer,
                  json=bankruptcy_body | {'input_unit': 'VND'}, status=422)
        model_base = f"{API}/admin/model-versions"
        registered, = http.json("GET", model_base, token=admin)
        assert registered["stage"] == "production" and registered["version"] == bootstrap.model_version
        assert registered["artifact_sha256"] == bootstrap.artifact_sha256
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
        for selected_year in (year - 1, year):
            result = queue(http, admin, selected_year, overwrite=True)
            assert result["total_companies"] == years[selected_year]
            assert result["model_version"] == registered["version"] and result["scored"] > 0
            assert result["scored"] + result["errors"] == result["total_companies"]
            print(f"Worker persisted real scores: {result}", flush=True)
        skipped = queue(http, admin, year)
        assert skipped["scored"] == 0 and skipped["skipped"] == result["scored"]
        assert skipped["errors"] == result["errors"]
        scheduled = celery.conf.beat_schedule["weekly-batch-scoring"]
        scheduled_task = celery.send_task(scheduled["task"], kwargs=scheduled["kwargs"])
        scheduled_result = wait_for_job(http, scheduled_task.id, admin)
        assert scheduled_result["year"] == year and scheduled_result["scored"] == result["scored"]
        stock, filters, filtered = verify_screening(http, analyst, viewer, year, years[year])
        verify_companies_portfolio(http, viewer, year, stock)
        print("Companies, portfolio and screening checked against the scored snapshot", flush=True)
        watchlist, item_route, item_path, task = verify_watchlist_alerts(
            http, engine, settings, celery, tokens, ids, year, registered, stock,
        )
        print("Watchlists and all four real-data alert rules checked, including task replay", flush=True)
        verify_reports(http, analyst, viewer, stock, watchlist, filters, filtered, settings, celery, ids["analyst"])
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
