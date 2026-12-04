from math import isfinite

from app.modules.analytics.schemas import AltmanComponent, AltmanMethod, AltmanResult, ReportedFinancials


METHOD = AltmanMethod()
REQUIRED = (
    "total_assets", "current_assets", "current_liabilities", "retained_earnings",
    "ebit", "equity", "liabilities",
)


def altman_z(financials: ReportedFinancials | None) -> AltmanResult:
    """Altman's non-financial Z double-prime variant with book equity and no intercept."""
    if financials is None:
        return AltmanResult(status="missing_statements")
    if financials.entity_type == "unknown":
        return AltmanResult(status="unknown_entity")
    if financials.entity_type != "non_financial":
        return AltmanResult(status="excluded_financial")

    values = {field: getattr(financials, field) for field in REQUIRED}
    missing = [field for field, value in values.items() if value is None]
    if missing:
        return AltmanResult(status="missing_inputs", fields=missing)

    invalid = [field for field, value in values.items() if not isfinite(value)]
    invalid.extend(field for field in ("total_assets", "liabilities") if values[field] <= 0)
    invalid.extend(field for field in ("current_assets", "current_liabilities") if values[field] < 0)
    if invalid:
        return AltmanResult(status="invalid_inputs", fields=list(dict.fromkeys(invalid)))

    assets = values["total_assets"]
    total_equity = values["equity"] + (financials.separate_noncontrolling_interest or 0.0)
    ratios = (
        ("working_capital", (values["current_assets"] - values["current_liabilities"]) / assets, 6.56),
        ("retained_earnings", values["retained_earnings"] / assets, 3.26),
        ("ebit", values["ebit"] / assets, 6.72),
        ("book_equity", total_equity / values["liabilities"], 1.05),
    )
    weighted = [(key, ratio, weight, ratio * weight) for key, ratio, weight in ratios]
    value = sum(row[3] for row in weighted)
    invalid_ratios = [key for key, ratio, _, contribution in weighted if not isfinite(ratio) or not isfinite(contribution)]
    if invalid_ratios or not isfinite(value):
        return AltmanResult(status="invalid_inputs", fields=invalid_ratios)

    flags = ["near_zero_liabilities"] if values["liabilities"] < 0.01 * assets else []
    zone = "distress" if value < METHOD.distress_below else "safe" if value > METHOD.safe_above else "grey"
    return AltmanResult(status="scored", value=value, zone=zone, flags=flags, components=[
        AltmanComponent(key=key, ratio=ratio, weight=weight, contribution=contribution)
        for key, ratio, weight, contribution in weighted
    ])
