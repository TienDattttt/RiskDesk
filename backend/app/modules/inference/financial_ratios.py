from math import isfinite


RATIO_PAIRS = {
    "debt_to_assets": ("liabilities", "total_assets"),
    "equity_to_assets": ("equity", "total_assets"),
    "current_ratio": ("current_assets", "current_liabilities"),
    "quick_ratio": ("quick_assets", "current_liabilities"),
    "cash_to_assets": ("cash", "total_assets"),
    "revenue_to_assets": ("revenue", "total_assets"),
    "net_margin": ("net_income", "revenue"),
    "roa": ("net_income", "total_assets"),
    "ebit_to_assets": ("ebit", "total_assets"),
    "interest_to_assets": ("interest_expense", "total_assets"),
    "cfo_to_liabilities": ("cfo", "liabilities"),
    "cfo_to_assets": ("cfo", "total_assets"),
}


def financial_ratios(amounts: dict[str, float]) -> dict[str, float]:
    """Derive observed ratios from statement amounts with a positive interest expense."""
    if "current_assets" in amounts and "inventories" in amounts:
        amounts = {**amounts, "quick_assets": amounts["current_assets"] - amounts["inventories"]}
    ratios = {}
    for name, (numerator, denominator) in RATIO_PAIRS.items():
        if numerator in amounts and amounts.get(denominator, 0) > 0:
            ratio = amounts[numerator] / amounts[denominator]
            if isfinite(ratio):
                ratios[name] = ratio
    return ratios
