from collections.abc import Mapping
from math import isfinite
from typing import Literal

from pydantic import BaseModel, Field


DISTRESS_BELOW = 1.81
SAFE_ABOVE = 2.99


class AltmanUSComponent(BaseModel):
    key: str
    label: str
    ratio: float
    weight: float
    contribution: float


class AltmanUSResult(BaseModel):
    variant: Literal["Z (1968)"] = "Z (1968)"
    status: Literal["ok", "insufficient_data"]
    value: float | None = None
    zone: Literal["distress", "grey", "safe"] | None = None
    distress_below: float = DISTRESS_BELOW
    safe_above: float = SAFE_ABOVE
    components: list[AltmanUSComponent] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)


def compute_altman_z_1968(features: Mapping[str, float]) -> AltmanUSResult:
    """Compute Altman's original 1968 Z-score for US public non-financial issuers."""
    required = ("X1", "X8", "X9", "X10", "X12", "X14", "X15", "X17")
    if any(key not in features or not isfinite(features[key]) for key in required):
        return AltmanUSResult(status="insufficient_data")

    total_assets = float(features["X10"])
    total_liabilities = float(features["X17"])
    if total_assets <= 0 or total_liabilities <= 0:
        return AltmanUSResult(status="insufficient_data")

    working_capital = float(features["X1"]) - float(features["X14"])
    retained_earnings = float(features["X15"])
    ebit = float(features["X12"])
    market_value = float(features["X8"])
    sales = float(features["X9"])

    specs = (
        ("working_capital_to_assets", "Vốn lưu động / Tổng tài sản", working_capital / total_assets, 1.2),
        ("retained_earnings_to_assets", "Lợi nhuận giữ lại / Tổng tài sản", retained_earnings / total_assets, 1.4),
        ("ebit_to_assets", "EBIT / Tổng tài sản", ebit / total_assets, 3.3),
        ("market_value_to_liabilities", "Vốn hóa / Tổng nợ phải trả", market_value / total_liabilities, 0.6),
        ("sales_to_assets", "Doanh thu thuần / Tổng tài sản", sales / total_assets, 1.0),
    )
    components: list[AltmanUSComponent] = []
    for key, label, ratio, weight in specs:
        contribution = ratio * weight
        if not isfinite(ratio) or not isfinite(contribution):
            return AltmanUSResult(status="insufficient_data")
        components.append(AltmanUSComponent(
            key=key, label=label, ratio=ratio, weight=weight, contribution=contribution,
        ))

    value = sum(item.contribution for item in components)
    if not isfinite(value):
        return AltmanUSResult(status="insufficient_data")

    zone: Literal["distress", "grey", "safe"] = (
        "distress" if value < DISTRESS_BELOW else "safe" if value > SAFE_ABOVE else "grey"
    )
    flags = ["near_zero_liabilities"] if total_liabilities < 0.01 * total_assets else []
    return AltmanUSResult(status="ok", value=value, zone=zone, components=components, flags=flags)
