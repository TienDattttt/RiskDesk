from collections.abc import Iterable
from pathlib import Path
from re import compile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


CellValue = str | int | float | None
INVALID_XML_CHARACTERS = compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def write_workbook(
    path: Path, title: str, headers: tuple[str, ...], rows: Iterable[tuple[CellValue, ...]],
) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    sheet.freeze_panes = "A2"
    sheet.append(tuple(INVALID_XML_CHARACTERS.sub("\ufffd", header) for header in headers))
    for cell in sheet[1]:
        cell.data_type = "s"
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="193657")
    wrap = Alignment(vertical="top", wrap_text=True)
    widths = [len(header) for header in headers]

    for row_number, values in enumerate(rows, start=2):
        for index, value in enumerate(values):
            if value is None:
                continue
            if isinstance(value, str):
                # Use literal text even for notes that Excel would recognize as a formula or an error.
                value = INVALID_XML_CHARACTERS.sub("\ufffd", value)
                cell = sheet.cell(row_number, index + 1, value)
                cell.data_type = "s"
                cell.number_format = "@"
                if value and value[0] in ("=", "+", "-", "@", "\t", "\r", "\n"):
                    cell.quotePrefix = True
                cell.alignment = wrap
                length = max(map(len, cell.value.splitlines()), default=0)
            else:
                cell = sheet.cell(row_number, index + 1, value)
                if isinstance(value, float):
                    cell.number_format = "0.0000"
                length = len(str(value))
            widths[index] = max(widths[index], length)

    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = max(12, min(60, width + 3))
    sheet.auto_filter.ref = sheet.dimensions
    workbook.save(path)
