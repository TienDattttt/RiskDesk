from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from threading import Lock
from textwrap import shorten
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from matplotlib import get_data_path
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.modules.companies.schemas import CompanySummary, Contribution, PeerComparison, ScoreBreakdown, ScoreHistory


DISCLAIMER = "Điểm lịch sử được tính lại từ số liệu đã thu thập."
FONT = "ReportSans"
BOLD = "ReportSansBold"
INK = HexColor("#193657")
MUTED = HexColor("#49627D")
PAPER = HexColor("#F1F5FA")
RISK_COLORS = {"high": "#A52A33", "medium": "#805600", "low": "#086956"}
RISK_NAMES = {"high": "Cao", "medium": "Trung bình", "low": "Thấp"}
METRIC_NAMES = {
    "debt_to_assets": "Nợ phải trả / Tổng tài sản",
    "equity_to_assets": "Vốn chủ sở hữu / Tổng tài sản",
    "current_ratio": "Hệ số thanh toán hiện hành",
    "quick_ratio": "Hệ số thanh toán nhanh",
    "cash_to_assets": "Tiền / Tổng tài sản",
    "revenue_to_assets": "Doanh thu / Tổng tài sản",
    "net_margin": "Biên lợi nhuận ròng",
    "roa": "Sinh lời trên tài sản",
    "ebit_to_assets": "Lợi nhuận trước lãi vay và thuế / Tổng tài sản",
    "interest_to_assets": "Chi phí lãi vay / Tổng tài sản",
    "cfo_to_liabilities": "Dòng tiền kinh doanh / Nợ",
    "cfo_to_assets": "Dòng tiền kinh doanh / Tổng tài sản",
    "total_assets": "Tổng tài sản (tỷ đồng)",
    "score": "Điểm dự báo",
    "leverage": "Đòn bẩy tài chính",
    "liquidity": "Thanh khoản",
}
MARGIN = 42
WIDTH = A4[0] - 2 * MARGIN
# Matplotlib and ReportLab share font state across requests in the same process.
_render_lock = Lock()


def _register_fonts() -> None:
    fonts = Path(get_data_path()) / "fonts" / "ttf"
    pdfmetrics.registerFont(TTFont(FONT, str(fonts / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont(BOLD, str(fonts / "DejaVuSans-Bold.ttf")))


def _chart(contributions: list[Contribution]) -> Image:
    figure = Figure(figsize=(7.1, 0.6 + 0.28 * len(contributions)), dpi=140, layout="constrained")
    canvas = FigureCanvasAgg(figure)
    axis = figure.add_subplot()
    values = [point.contribution for point in contributions]
    labels = [shorten(_metric_name(point.feature), width=38, placeholder="…") for point in contributions]
    axis.barh(range(len(values)), values, color=["#A52A33" if value > 0 else "#19756C" for value in values])
    axis.set_yticks(range(len(values)), labels, parse_math=False)
    axis.invert_yaxis()
    axis.axvline(0, color="#49627D", linewidth=0.8)
    axis.set_xlabel("Giảm điểm                                        Tăng điểm", fontsize=8)
    span = max(abs(value) for value in values)
    axis.set_xlim(-span * 1.08, span * 1.08)
    axis.set_xticks([])
    axis.tick_params(axis="both", labelsize=8, length=0)
    axis.spines[["top", "right", "left"]].set_visible(False)
    png = BytesIO()
    canvas.print_png(png)
    png.seek(0)
    return Image(png, width=WIDTH, height=figure.get_figheight() * WIDTH / figure.get_figwidth())


def _paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(text), style)


def _table(rows: list[tuple[str, ...]], widths: tuple[float, ...]) -> Table:
    body = ParagraphStyle("Cell", fontName=FONT, fontSize=8, leading=11, textColor=INK, splitLongWords=True)
    heading = ParagraphStyle("CellHeading", parent=body, fontName=BOLD, textColor=white)
    table = Table(
        [[_paragraph(value, heading if index == 0 else body) for value in row] for index, row in enumerate(rows)],
        colWidths=[WIDTH * width for width in widths],
        repeatRows=1,
        splitInRow=1,
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [PAPER, white]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return table


def _number(value: float | None) -> str:
    return "—" if value is None else f"{value:,.2f}".translate(str.maketrans(",.", ".,")).rstrip("0").rstrip(",")


def _percent(value: float | None) -> str:
    if value is None:
        return "—"
    if 0 < value < 0.0005:
        return "<0,1%"
    if 0.9995 <= value < 1:
        return ">99,9%"
    return f"{value * 100:.1f}".replace(".", ",") + "%"


def _metric_name(key: str) -> str:
    if key.endswith("_lag1"):
        return _metric_name(key[:-5]) + " (năm trước)"
    return METRIC_NAMES.get(key, key.replace("_", " ").capitalize())


def _report_value(key: str, value: float | None) -> str:
    if value is None:
        return "—"
    if key == "total_assets":
        return _number(value / 1e9)
    if key in {"current_ratio", "quick_ratio", "revenue_to_assets"}:
        return _number(value) + " lần"
    if key in METRIC_NAMES and key not in {"leverage", "liquidity"}:
        return _percent(value)
    return _number(value)


def write_company_pdf(
    path: Path,
    company: CompanySummary,
    score: ScoreBreakdown,
    history: ScoreHistory,
    peers: PeerComparison | None,
    created_at: datetime,
    *,
    reproduced: bool,
) -> None:
    with _render_lock:
        _register_fonts()
        _build_company_pdf(path, company, score, history, peers, created_at, reproduced)


def _build_company_pdf(
    path: Path,
    company: CompanySummary,
    score: ScoreBreakdown,
    history: ScoreHistory,
    peers: PeerComparison | None,
    created_at: datetime,
    reproduced: bool,
) -> None:
    title = ParagraphStyle("Title", fontName=BOLD, fontSize=22, leading=27, textColor=INK, spaceAfter=8)
    heading = ParagraphStyle(
        "Heading", fontName=BOLD, fontSize=13, leading=17, textColor=INK,
        spaceBefore=15, spaceAfter=5, keepWithNext=True,
    )
    body = ParagraphStyle("Body", fontName=FONT, fontSize=9, leading=13, textColor=MUTED, spaceAfter=6)
    risk = ParagraphStyle("Risk", parent=heading, textColor=HexColor(RISK_COLORS[score.risk_level]), spaceBefore=5)
    doc = SimpleDocTemplate(
        str(path), pagesize=A4, title=f"{company.ticker} | Dự báo kiệt quệ tài chính",
        leftMargin=MARGIN - 6, rightMargin=MARGIN - 6, topMargin=38, bottomMargin=62,
    )
    story = [
        _paragraph(f"{company.ticker} · {peers.exchange if peers else company.exchange} · Báo cáo năm {score.fiscal_year}", body),
        _paragraph(company.name, title),
        _paragraph(f"Dự báo cho năm {score.fiscal_year + 1} · Rủi ro {RISK_NAMES[score.risk_level].lower()}", risk),
        _paragraph(f"Điểm dự báo {_percent(score.score)}. Điểm càng cao, tín hiệu rủi ro càng mạnh.", body),
        _paragraph("Yếu tố ảnh hưởng đến dự báo", heading),
    ]
    contributions = [point for point in score.contributions if point.contribution != 0][:10]
    if contributions:
        if reproduced:
            story.append(_paragraph("Diễn giải được tính lại từ số liệu tài chính của kỳ báo cáo.", body))
        story.append(_chart(contributions))
        for name, direction in (("Tăng điểm", 1), ("Giảm điểm", -1)):
            factors = [_metric_name(point.feature) for point in contributions if direction * point.contribution > 0]
            if factors:
                story.append(_paragraph(f"{name} · {', '.join(factors)}", body))
    else:
        story.append(_paragraph("Chưa có diễn giải cho dự báo này.", body))

    story.append(_paragraph("Lịch sử dự báo", heading))
    if len({point.model_version for point in history.items}) <= 1:
        trend = [("Năm tài chính", "Điểm dự báo", "Mức rủi ro")]
        trend.extend((str(point.fiscal_year), _percent(point.score), RISK_NAMES[point.risk_level]) for point in history.items)
        story.append(_table(trend, (0.3, 0.35, 0.35)))
    else:
        story.append(_paragraph("Cách tính điểm đã thay đổi giữa các kỳ. Xem mức rủi ro theo từng năm.", body))
        trend = [("Năm tài chính", "Mức rủi ro")]
        trend.extend((str(point.fiscal_year), RISK_NAMES[point.risk_level]) for point in history.items)
        story.append(_table(trend, (0.5, 0.5)))
    story.append(_paragraph("Đối chiếu với doanh nghiệp cùng quy mô", heading))
    if peers is None:
        story.append(_paragraph(f"Chưa có dữ liệu đối chiếu cho năm {score.fiscal_year}.", body))
    else:
        story.extend(_peer_sections(peers, body))

    local_time = (created_at if created_at.tzinfo else created_at.replace(tzinfo=UTC)).astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))

    def footer(canvas, document) -> None:
        canvas.saveState()
        canvas.setStrokeColor(PAPER)
        canvas.line(MARGIN, 52, A4[0] - MARGIN, 52)
        canvas.setFont(FONT, 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(MARGIN, 39, f"Tạo lúc {local_time:%H:%M %d/%m/%Y} (giờ Việt Nam)")
        canvas.drawString(MARGIN, 26, DISCLAIMER)
        canvas.drawRightString(A4[0] - MARGIN, 26, str(document.page))
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)


def _peer_sections(peers: PeerComparison, body: ParagraphStyle) -> list:
    description = f"Năm {peers.fiscal_year} · {peers.peer_count} doanh nghiệp cùng sàn và nhóm quy mô"
    if peers.industry:
        description += f" · Ngành {peers.industry}"
    comparison = [("Chỉ tiêu", "Doanh nghiệp", "Trung bình nhóm", "Trung bình ngành")]
    metrics = [(key, metric) for key, metric in sorted(peers.metrics.items()) if key in METRIC_NAMES]
    if peers.score is not None:
        metrics.insert(0, ("score", peers.score))
    comparison.extend(
        (_metric_name(key), _report_value(key, metric.value), _report_value(key, metric.peer_average),
         _report_value(key, metric.industry_average))
        for key, metric in metrics
    )
    sections = [_paragraph(description, body), _table(comparison, (0.40, 0.18, 0.21, 0.21))]
    if peers.peers:
        members = [("Mã", "Doanh nghiệp", "Tổng tài sản (tỷ đồng)")]
        members.extend((peer.ticker, peer.name, _report_value("total_assets", peer.total_assets)) for peer in peers.peers[:10])
        sections.append(Spacer(1, 8))
        if peers.peer_count > 10:
            sections.append(_paragraph("10 doanh nghiệp đầu tiên theo mã chứng khoán", body))
        sections.append(_table(members, (0.16, 0.62, 0.22)))
    return sections
