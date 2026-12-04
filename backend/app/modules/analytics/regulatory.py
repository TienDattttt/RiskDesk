"""Vietnamese Decree 155/2020/ND-CP Art. 120 financial distress warning flags."""

from collections.abc import Sequence

from app.modules.analytics.schemas import RegulatoryFlags, ReportedFinancials


EXCLUDED_ENTITY_TYPES = ("bank", "insurance", "securities", "unknown")


def evaluate_vn_regulatory_flags(
    history: Sequence[ReportedFinancials] | Sequence[tuple[int, ReportedFinancials | None]],
    target_year: int | None = None,
) -> RegulatoryFlags:
    """Evaluate Decree 155/2020/NĐ-CP Art. 120 warning signals over annual reports."""
    by_year: dict[int, ReportedFinancials | None] = {}
    has_explicit_years = False
    for idx, item in enumerate(history):
        if isinstance(item, tuple):
            year, financials = item
            has_explicit_years = True
        else:
            year, financials = idx, item
        by_year[year] = financials

    if not by_year:
        return RegulatoryFlags(status="insufficient_data", evaluated_year=target_year)

    resolved_target = target_year if target_year is not None else max(by_year)
    evaluated_year = target_year if target_year is not None else (resolved_target if has_explicit_years else None)

    latest = by_year.get(resolved_target)
    if latest is None:
        return RegulatoryFlags(status="insufficient_data", evaluated_year=evaluated_year)

    if latest.entity_type in EXCLUDED_ENTITY_TYPES:
        return RegulatoryFlags(
            status="excluded_financial",
            evaluated_year=evaluated_year,
            notes=[
                "Doanh nghiệp thuộc nhóm tài chính hoặc chưa xác định loại hình — không áp dụng kiểm tra hủy niêm yết theo Nghị định 155/2020/NĐ-CP Điều 120."
            ],
        )

    entries = sorted(
        (year, financials)
        for year, financials in by_year.items()
        if year <= resolved_target
        and financials is not None
        and financials.entity_type not in EXCLUDED_ENTITY_TYPES
    )
    if not entries:
        return RegulatoryFlags(status="insufficient_data", evaluated_year=evaluated_year)

    total_equity = None if latest.equity is None else latest.equity + (latest.separate_noncontrolling_interest or 0.0)
    negative_equity = total_equity is not None and total_equity < 0
    accumulated_loss = latest.retained_earnings is not None and latest.retained_earnings < 0

    loss_streak = 0
    expected_year: int | None = resolved_target
    for year, financials in reversed(entries):
        if expected_year is not None and year != expected_year:
            break
        if financials.net_income is None or financials.net_income >= 0:
            break
        loss_streak += 1
        expected_year = year - 1

    consecutive_2y = loss_streak >= 2
    consecutive_3y = loss_streak >= 3
    delisting_risk = negative_equity or consecutive_3y

    notes: list[str] = []
    if negative_equity:
        notes.append("Vốn chủ sở hữu hợp nhất âm (dấu hiệu hủy niêm yết bắt buộc theo Nghị định 155/2020/NĐ-CP Điều 120).")
    if consecutive_3y:
        notes.append("Lỗ ròng 3 năm liên tiếp (nguy cơ hủy niêm yết bắt buộc theo Nghị định 155/2020/NĐ-CP Điều 120).")
    elif consecutive_2y:
        notes.append("Lỗ ròng 2 năm liên tiếp (cần theo dõi ngưỡng 3 năm theo Nghị định 155/2020/NĐ-CP Điều 120).")
    if accumulated_loss:
        notes.append("Lợi nhuận sau thuế chưa phân phối đang âm (lỗ lũy kế).")

    return RegulatoryFlags(
        status="evaluated",
        evaluated_year=evaluated_year,
        negative_equity=negative_equity,
        accumulated_loss=accumulated_loss,
        consecutive_losses_2y=consecutive_2y,
        consecutive_losses_3y=consecutive_3y,
        decree_155_delisting_risk=delisting_risk,
        notes=notes,
    )
