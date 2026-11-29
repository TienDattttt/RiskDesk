import pytest

from app.modules.analytics.altman import altman_z
from app.modules.analytics.schemas import ReportedFinancials
from app.modules.analytics.service import score_histogram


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
