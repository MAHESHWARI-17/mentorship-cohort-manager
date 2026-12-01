"""Generate .xlsx error report for invalid bulk upload rows."""
import io
from typing import List
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from app.services.bulk_upload.config import BulkKindConfig

FORMULA_PREFIXES = ("=", "+", "-", "@")


def neutralize_cell(value) -> str:
    if value is None:
        return ""
    text = str(value)
    if text.lstrip().startswith(FORMULA_PREFIXES):
        return f"'{text}"
    return text


def build_error_report_bytes(config: BulkKindConfig, rows: List[dict]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Errors"

    headers = ["Row #", *config.headers, "Errors"]
    header_fill = PatternFill(start_color="FEF2F2", end_color="FEF2F2", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="991B1B")

    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.fill = header_fill
        cell.font = header_font

    invalid_rows = [r for r in rows if r.get("status") == "invalid"]
    for out_idx, row in enumerate(invalid_rows, start=2):
        error_text = "; ".join(
            f"{err.get('field')}: {err.get('message')}" for err in (row.get("errors") or [])
        )
        values = [
            row.get("rowNumber"),
            neutralize_cell(row.get("name")),
            neutralize_cell(row.get("email")),
            neutralize_cell(row.get("employeeId")),
            neutralize_cell(row.get("location")),
            neutralize_cell(row.get("timezone")),
            neutralize_cell(error_text),
        ]
        for col_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=out_idx, column=col_idx, value=val)
            if col_idx == 4:
                cell.number_format = "@"

    widths = [10, 28, 32, 16, 22, 20, 56]
    for col_idx, width in enumerate(widths, start=1):
        col_letter = chr(ord("A") + col_idx - 1)
        ws.column_dimensions[col_letter].width = width

    ws.freeze_panes = "A2"

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
