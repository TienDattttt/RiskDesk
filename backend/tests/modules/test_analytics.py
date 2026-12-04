import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.analytics.altman import altman_z
from app.modules.analytics.regulatory import evaluate_vn_regulatory_flags
from app.modules.analytics.schemas import ReportedFinancials
from app.modules.analytics.service import score_histogram
from app.modules.companies.models import Company, FinancialFeature
from app.modules.scores.models import Score


@pytest.fixture
def financials():
    return ReportedFinancials(
        entity_type="non_financial", total_assets=100, current_assets=35,
        current_liabilities=15, retained_earnings=-2, ebit=10,
        equity=60, liabilities=40,
    )


def test_z_double_prime_uses_book_equity_and_a_signed_earnings_input(financials):
    result = altman_z(financials)
    assert result.status == "scored"
    assert result.value == pytest.approx(6.56 * 0.2 + 3.26 * -0.02 + 6.72 * 0.1 + 1.05 * 1.5)
    assert result.zone == "safe"
    assert sum(item.contribution for item in result.components) == pytest.approx(result.value)
    assert [item.key for item in result.components] == [
        "working_capital", "retained_earnings", "ebit", "book_equity",
    ]


@pytest.mark.parametrize(("change", "status", "fields"), [
    ({"ebit": None}, "missing_inputs", ["ebit"]),
    ({"liabilities": 0}, "invalid_inputs", ["liabilities"]),
    ({"current_liabilities": -1}, "invalid_inputs", ["current_liabilities"]),
    ({"entity_type": "bank"}, "excluded_financial", []),
    ({"entity_type": "unknown"}, "unknown_entity", []),
])
def test_unavailable_scores_explain_the_reason_without_imputation(financials, change, status, fields):
    result = altman_z(financials.model_copy(update=change))
    assert (result.status, result.fields) == (status, fields)
    assert result.value is None and result.zone is None and not result.components


def test_zero_earnings_and_zero_working_capital_are_observations(financials):
    result = altman_z(financials.model_copy(update={
        "current_assets": 15, "retained_earnings": 0, "ebit": 0, "equity": 0,
    }))
    assert result.status == "scored"
    assert result.value == 0
    assert result.zone == "distress"
    assert altman_z(None).status == "missing_statements"


def test_histogram_is_half_open_except_for_the_final_bin():
    buckets = score_histogram([None, 0, 0.0999, 0.1, 0.3, 0.9, 1])
    assert [item.count for item in buckets] == [2, 1, 0, 1, 0, 0, 0, 0, 0, 2]
    assert buckets[0].lower == 0 and buckets[-1].upper == 1


def test_altman_includes_separate_nci_and_flags_near_zero_liabilities(financials):
    with_nci = financials.model_copy(update={"separate_noncontrolling_interest": 20})
    scored = altman_z(with_nci)
    assert scored.status == "scored"
    assert scored.flags == []
    assert scored.value == pytest.approx(6.56 * 0.2 + 3.26 * -0.02 + 6.72 * 0.1 + 1.05 * ((60 + 20) / 40))

    near_zero = financials.model_copy(update={"liabilities": 0.5, "equity": 99.5})
    flagged = altman_z(near_zero)
    assert flagged.status == "scored"
    assert flagged.flags == ["near_zero_liabilities"]


def test_evaluate_vn_regulatory_flags_decree_155():
    clean = [
        (2023, ReportedFinancials(entity_type="non_financial", equity=50, retained_earnings=5, net_income=10)),
        (2024, ReportedFinancials(entity_type="non_financial", equity=55, retained_earnings=8, net_income=6)),
    ]
    assert evaluate_vn_regulatory_flags(clean).model_dump() == {
        "status": "evaluated",
        "evaluated_year": 2024,
        "negative_equity": False,
        "accumulated_loss": False,
        "consecutive_losses_2y": False,
        "consecutive_losses_3y": False,
        "decree_155_delisting_risk": False,
        "notes": [],
    }

    two_years_loss = [
        (2022, ReportedFinancials(entity_type="non_financial", equity=50, retained_earnings=2, net_income=4)),
        (2023, ReportedFinancials(entity_type="non_financial", equity=40, retained_earnings=0, net_income=-3)),
        (2024, ReportedFinancials(entity_type="non_financial", equity=20, retained_earnings=-5, net_income=-8)),
    ]
    flags_2y = evaluate_vn_regulatory_flags(two_years_loss)
    assert flags_2y.consecutive_losses_2y is True
    assert flags_2y.consecutive_losses_3y is False
    assert flags_2y.accumulated_loss is True
    assert flags_2y.negative_equity is False
    assert flags_2y.decree_155_delisting_risk is False

    # Separate NCI positive keeps total equity positive even if parent equity is slightly negative.
    nci_offset = [
        (2022, ReportedFinancials(entity_type="non_financial", equity=10, net_income=-1)),
        (2023, ReportedFinancials(entity_type="non_financial", equity=5, net_income=-2)),
        (2024, ReportedFinancials(
            entity_type="non_financial", equity=-3, separate_noncontrolling_interest=5,
            retained_earnings=-12, net_income=-4,
        )),
    ]
    flags_3y = evaluate_vn_regulatory_flags(nci_offset)
    assert flags_3y.negative_equity is False
    assert flags_3y.consecutive_losses_3y is True
    assert flags_3y.decree_155_delisting_risk is True

    # Negative equity alone also triggers Decree 155 delisting risk.
    neg_eq = [(2024, ReportedFinancials(entity_type="non_financial", equity=-10, net_income=1))]
    flags_neg = evaluate_vn_regulatory_flags(neg_eq)
    assert flags_neg.status == "evaluated"
    assert flags_neg.evaluated_year == 2024
    assert flags_neg.negative_equity is True
    assert flags_neg.decree_155_delisting_risk is True

    # Financial / unknown entities are excluded on the target year even if prior years were non_financial.
    for sector in ("bank", "insurance", "securities", "unknown"):
        excluded = [
            (2023, ReportedFinancials(entity_type="non_financial", equity=-10, net_income=-5)),
            (2024, ReportedFinancials(entity_type=sector, equity=-10, net_income=-5)),
        ]
        res = evaluate_vn_regulatory_flags(excluded, target_year=2024)
        assert res.status == "excluded_financial"
        assert res.evaluated_year == 2024
        assert res.decree_155_delisting_risk is False
        assert res.negative_equity is False
        assert len(res.notes) > 0

    # Missing financials on target year returns insufficient_data rather than falling back to prior years.
    missing_target = [
        (2023, ReportedFinancials(entity_type="non_financial", equity=-10, net_income=-5)),
        (2024, None),
    ]
    res_missing = evaluate_vn_regulatory_flags(missing_target, target_year=2024)
    assert res_missing.status == "insufficient_data"
    assert res_missing.evaluated_year == 2024
    assert res_missing.decree_155_delisting_risk is False

    res_empty = evaluate_vn_regulatory_flags([])
    assert res_empty.status == "insufficient_data"
    assert res_empty.evaluated_year is None

    # Temporal scoping evaluates up to target_year and ignores future years.
    timeline = [
        (2022, ReportedFinancials(entity_type="non_financial", equity=20, net_income=-1)),
        (2023, ReportedFinancials(entity_type="non_financial", equity=15, net_income=-2)),
        (2024, ReportedFinancials(entity_type="non_financial", equity=10, net_income=-3)),
        (2025, ReportedFinancials(entity_type="non_financial", equity=25, net_income=12)),
    ]
    at_2024 = evaluate_vn_regulatory_flags(timeline, target_year=2024)
    assert at_2024.status == "evaluated"
    assert at_2024.evaluated_year == 2024
    assert at_2024.consecutive_losses_3y is True
    assert at_2024.decree_155_delisting_risk is True
    at_2025 = evaluate_vn_regulatory_flags(timeline, target_year=2025)
    assert at_2025.evaluated_year == 2025
    assert at_2025.consecutive_losses_2y is False
    assert at_2025.consecutive_losses_3y is False


def test_market_and_company_analytics_endpoints_on_real_db(seeded_settings, login):
    with TestClient(create_app(seeded_settings)) as client:
        with client.app.state.session_factory.begin() as session:
            fpt = Company(ticker="FPT", exchange="HOSE", name="FPT Corp")
            bank = Company(ticker="VCB", exchange="HOSE", name="VCB Bank")
            session.add_all([fpt, bank])
            session.flush()
            for year, equity, retained, ni, score in (
                (2023, 50, -2, -5, 0.35),
                (2024, 40, -6, -9, 0.72),
                (2025, -1, -15, -12, 0.85),
            ):
                session.add(FinancialFeature(
                    company_id=fpt.id, fiscal_year=year,
                    feature_data=json.dumps({
                        "reported_financials": ReportedFinancials(
                            entity_type="non_financial", exchange="HOSE", total_assets=100,
                            current_assets=45, current_liabilities=20, liabilities=60,
                            equity=equity, retained_earnings=retained, ebit=8, net_income=ni,
                        ).model_dump(),
                    }),
                ))
                session.add(Score(
                    company_id=fpt.id, fiscal_year=year, score=score, threshold=0.7,
                    prediction=score >= 0.7, model_version="test-v1", run_purpose="production",
                    scored_at=datetime(2026, 1, 1),
                ))
            session.add(FinancialFeature(
                company_id=bank.id, fiscal_year=2025,
                feature_data=json.dumps({
                    "reported_financials": ReportedFinancials(
                        entity_type="bank", exchange="HOSE", total_assets=9000, liabilities=8000, equity=1000, net_income=50,
                    ).model_dump(),
                }),
            ))

        assert client.get("/api/v1/analytics/market").status_code == 401
        viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}
        market = client.get("/api/v1/analytics/market?year=2025", headers=viewer)
        assert market.status_code == 200, market.text
        body = market.json()
        assert body["year"] == 2025
        by_ticker = {row["ticker"]: row for row in body["companies"]}
        assert by_ticker["FPT"]["ml_score"] == 0.85
        assert by_ticker["FPT"]["altman_zone"] in ("distress", "grey", "safe")
        assert by_ticker["VCB"]["altman_z"] is None and by_ticker["VCB"]["altman_zone"] is None

        company = client.get("/api/v1/analytics/companies/FPT?years=5", headers=viewer)
        assert company.status_code == 200, company.text
        comp_body = company.json()
        assert [row["year"] for row in comp_body["years"]] == [2023, 2024, 2025]
        assert comp_body["regulatory"]["consecutive_losses_3y"] is True
        assert comp_body["regulatory"]["negative_equity"] is True
        assert comp_body["regulatory"]["decree_155_delisting_risk"] is True
        assert client.get("/api/v1/analytics/companies/MISSING", headers=viewer).status_code == 404


def test_analytics_remediation_contracts_on_real_db(seeded_settings, login):
    with TestClient(create_app(seeded_settings)) as client:
        with client.app.state.session_factory.begin() as session:
            fpt = Company(ticker="FPT", exchange="HOSE", name="FPT Corp")
            hnx = Company(ticker="SHS", exchange="HNX", name="SHS HNX")
            bank = Company(ticker="VCB", exchange="HOSE", name="VCB Bank")
            score_only = Company(ticker="NOSUM", exchange="HOSE", name="No Statements")
            session.add_all([fpt, hnx, bank, score_only])
            session.flush()

            # 2022-2024 losses, 2025 profit for FPT
            for year, equity, retained, ni, score in (
                (2022, 60, 5, -2, 0.20),
                (2023, 50, -2, -5, 0.35),
                (2024, 40, -6, -9, 0.72),
                (2025, 55, 4, 15, 0.25),
            ):
                session.add(FinancialFeature(
                    company_id=fpt.id, fiscal_year=year,
                    feature_data=json.dumps({
                        "reported_financials": ReportedFinancials(
                            entity_type="non_financial", exchange="HOSE", total_assets=100,
                            current_assets=45, current_liabilities=20, liabilities=60,
                            equity=equity, retained_earnings=retained, ebit=8, net_income=ni,
                        ).model_dump(),
                    }),
                ))
                session.add(Score(
                    company_id=fpt.id, fiscal_year=year, score=score, threshold=0.7,
                    prediction=score >= 0.7, model_version="test-v1", run_purpose="production",
                    scored_at=datetime(2026, 1, 1),
                ))

            # HNX company with 2025 financial & score
            session.add(FinancialFeature(
                company_id=hnx.id, fiscal_year=2025,
                feature_data=json.dumps({
                    "reported_financials": ReportedFinancials(
                        entity_type="non_financial", exchange="HNX", total_assets=200,
                        current_assets=90, current_liabilities=40, liabilities=100,
                        equity=100, retained_earnings=20, ebit=15, net_income=10,
                    ).model_dump(),
                }),
            ))
            session.add(Score(
                company_id=hnx.id, fiscal_year=2025, score=0.82, threshold=0.7,
                prediction=True, model_version="test-v1", run_purpose="production",
                scored_at=datetime(2026, 1, 1),
            ))

            # Bank in 2025
            session.add(FinancialFeature(
                company_id=bank.id, fiscal_year=2025,
                feature_data=json.dumps({
                    "reported_financials": ReportedFinancials(
                        entity_type="bank", exchange="HOSE", total_assets=9000, liabilities=8000, equity=1000, net_income=50,
                    ).model_dump(),
                }),
            ))

            # score_only has 2024 financials with negative equity, but 2025 has ONLY Score (no financials)
            session.add(FinancialFeature(
                company_id=score_only.id, fiscal_year=2024,
                feature_data=json.dumps({
                    "reported_financials": ReportedFinancials(
                        entity_type="non_financial", exchange="HOSE", total_assets=100,
                        current_assets=30, current_liabilities=20, liabilities=110,
                        equity=-10, retained_earnings=-20, ebit=-2, net_income=-5,
                    ).model_dump(),
                }),
            ))
            session.add(Score(
                company_id=score_only.id, fiscal_year=2025, score=0.55, threshold=0.7,
                prediction=False, model_version="test-v1", run_purpose="production",
                scored_at=datetime(2026, 1, 1),
            ))

        viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}

        # 1. ExchangeHeatmap must still contain BOTH HOSE and HNX when exchange=HOSE filters market analytics.
        market_hose = client.get("/api/v1/analytics/market?year=2025&exchange=HOSE", headers=viewer)
        assert market_hose.status_code == 200, market_hose.text
        m_body = market_hose.json()
        assert {row["ticker"] for row in m_body["companies"]} == {"FPT", "VCB", "NOSUM"}
        ex_map = {(row["year"], row["exchange"]): row for row in m_body["exchange_history"]}
        assert (2025, "HOSE") in ex_map and (2025, "HNX") in ex_map
        assert ex_map[(2025, "HNX")]["scored"] == 1 and ex_map[(2025, "HNX")]["high"] == 1

        # 2. AnalyticsCompanyPoint includes entity_type and altman_status.
        pts = {row["ticker"]: row for row in m_body["companies"]}
        assert (pts["FPT"]["entity_type"], pts["FPT"]["altman_status"]) == ("non_financial", "scored")
        assert (pts["VCB"]["entity_type"], pts["VCB"]["altman_status"]) == ("bank", "excluded_financial")
        assert (pts["NOSUM"]["entity_type"], pts["NOSUM"]["altman_status"]) == (None, "missing_statements")

        # 3. Temporal scoping with years=2 & year=2024 preserves 3-year consecutive loss detection via lookback.
        fpt_2024 = client.get("/api/v1/analytics/companies/FPT?years=2&year=2024", headers=viewer)
        assert fpt_2024.status_code == 200, fpt_2024.text
        f_body = fpt_2024.json()
        assert [row["year"] for row in f_body["years"]] == [2023, 2024]
        assert f_body["regulatory"]["status"] == "evaluated"
        assert f_body["regulatory"]["evaluated_year"] == 2024
        assert f_body["regulatory"]["consecutive_losses_3y"] is True
        assert f_body["regulatory"]["decree_155_delisting_risk"] is True
        assert f_body["years"][0]["regulatory_flags"]["evaluated_year"] == 2023
        assert f_body["years"][0]["regulatory_flags"]["consecutive_losses_2y"] is True
        assert f_body["years"][0]["regulatory_flags"]["consecutive_losses_3y"] is False
        assert f_body["years"][1]["regulatory_flags"]["evaluated_year"] == 2024
        assert f_body["years"][1]["regulatory_flags"]["consecutive_losses_3y"] is True

        # Bank regulatory status is excluded_financial
        vcb_resp = client.get("/api/v1/analytics/companies/VCB?year=2025", headers=viewer)
        assert vcb_resp.status_code == 200, vcb_resp.text
        assert vcb_resp.json()["regulatory"]["status"] == "excluded_financial"
        assert vcb_resp.json()["regulatory"]["evaluated_year"] == 2025
        assert vcb_resp.json()["years"][0]["regulatory_flags"]["status"] == "excluded_financial"

        # Score-only year returns insufficient_data rather than leaking 2024 flags
        nosum_resp = client.get("/api/v1/analytics/companies/NOSUM?year=2025", headers=viewer)
        assert nosum_resp.status_code == 200, nosum_resp.text
        assert nosum_resp.json()["regulatory"]["status"] == "insufficient_data"
        assert nosum_resp.json()["regulatory"]["evaluated_year"] == 2025
        assert nosum_resp.json()["regulatory"]["negative_equity"] is False

        # Year bounds validation on /analytics/companies/{ticker}
        assert client.get("/api/v1/analytics/companies/FPT?year=1989", headers=viewer).status_code == 422
        assert client.get("/api/v1/analytics/companies/FPT?year=2101", headers=viewer).status_code == 422

        # 4. Malformed / overlong ticker returns 404 consistently with /companies/{ticker}
        for bad_ticker in ("THIS_TICKER_IS_WAY_TOO_LONG_25", "BAD$TICKER", "%20%20%20"):
            assert client.get(f"/api/v1/analytics/companies/{bad_ticker}", headers=viewer).status_code == 404
            assert client.get(f"/api/v1/companies/{bad_ticker}", headers=viewer).status_code == 404
