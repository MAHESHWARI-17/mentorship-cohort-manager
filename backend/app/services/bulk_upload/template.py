"""Excel (.xlsx) template generator for trainee and mentor bulk uploads."""
import io
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Protection
from openpyxl.worksheet.datavalidation import DataValidation

from app.core.locations import LOCATIONS, location_label
from app.services.bulk_upload.config import BulkKindConfig

MAX_TEMPLATE_ROWS = 500


def build_template_bytes(config: BulkKindConfig) -> bytes:
    wb = Workbook()

    # 1. Instructions sheet
    instructions_ws = wb.active
    instructions_ws.title = "Instructions"
    instructions_ws.column_dimensions["A"].width = 28
    instructions_ws.column_dimensions["B"].width = 86

    title_font = Font(name="Calibri", size=14, bold=True, color="065F46")
    header_font = Font(name="Calibri", size=11, bold=True, color="1E293B")
    body_font = Font(name="Calibri", size=11, color="334155")

    instructions_ws["A1"] = f"{config.sheet_name} Bulk Upload Template"
    instructions_ws["A1"].font = title_font

    location_note = (
        "Required. Choose a supported city from the dropdown."
        if config.location_required
        else "Optional for mentors. If provided, choose a supported city from the dropdown."
    )
    guide_rows = [
        ("How to use", f"Fill in one {config.singular} per row on the '{config.sheet_name}' sheet (up to {MAX_TEMPLATE_ROWS} rows)."),
        ("Example row", "Row 2 contains a clearly marked example row. Delete or replace it before uploading."),
        ("Full Name *", "Required. 1 to 100 characters."),
        ("Email *", "Required. Must be a unique @mphasis.com email address."),
        ("Employee ID *", "Required. Exactly 7 digits (formatted as Text so leading zeros are preserved)."),
        ("Location", location_note),
        ("Time Zone (auto)", "Automatically populated from Location and locked. Do not edit manually."),
        ("File limits", "Save as .xlsx, max 2 MB, max 500 data rows. Do not rename headers or sheets."),
    ]
    for idx, (topic, desc) in enumerate(guide_rows, start=3):
        c1 = instructions_ws.cell(row=idx, column=1, value=topic)
        c2 = instructions_ws.cell(row=idx, column=2, value=desc)
        c1.font = header_font
        c2.font = body_font
        c1.alignment = Alignment(vertical="top")
        c2.alignment = Alignment(wrap_text=True, vertical="top")

    # 2. Data sheet ("Trainees" or "Mentors")
    data_ws = wb.create_sheet(title=config.sheet_name)
    data_ws.freeze_panes = "A2"

    header_fill = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")
    header_style_font = Font(name="Calibri", size=11, bold=True, color="065F46")
    example_font = Font(name="Calibri", size=11, italic=True, color="64748B")
    locked_protection = Protection(locked=True)
    unlocked_protection = Protection(locked=False)

    col_widths = [32, 34, 18, 24, 24]
    for col_idx, header in enumerate(config.headers, start=1):
        cell = data_ws.cell(row=1, column=col_idx, value=header)
        cell.font = header_style_font
        cell.fill = header_fill
        cell.protection = locked_protection
        col_letter = chr(ord("A") + col_idx - 1)
        data_ws.column_dimensions[col_letter].width = col_widths[col_idx - 1]

    data_ws.column_dimensions["C"].number_format = "@"

    last_data_row = 1 + MAX_TEMPLATE_ROWS  # rows 2..501
    for row_idx in range(2, last_data_row + 1):
        for col_idx in range(1, 5):
            c = data_ws.cell(row=row_idx, column=col_idx)
            c.protection = unlocked_protection
            if col_idx == 3:
                c.number_format = "@"
        tz_cell = data_ws.cell(
            row=row_idx,
            column=5,
            value=f'=IFERROR(VLOOKUP(D{row_idx},Lists!$A:$B,2,FALSE),"")',
        )
        tz_cell.protection = locked_protection

    # Example row in row 2 (A2..D2; E2 keeps its VLOOKUP formula)
    for col_idx in range(1, 5):
        ex_cell = data_ws.cell(row=2, column=col_idx, value=config.example_row[col_idx - 1])
        ex_cell.font = example_font
        ex_cell.protection = unlocked_protection
        if col_idx == 3:
            ex_cell.number_format = "@"

    # 3. Very-hidden Lists sheet (India then USA)
    lists_ws = wb.create_sheet(title="Lists")
    lists_ws.sheet_state = "veryHidden"
    lists_ws.cell(row=1, column=1, value="Location")
    lists_ws.cell(row=1, column=2, value="Time Zone")
    for idx, item in enumerate(LOCATIONS, start=2):
        lists_ws.cell(row=idx, column=1, value=location_label(item["city"], item["country"]))
        lists_ws.cell(row=idx, column=2, value=item["timezone"])

    # Dropdown data validation on D2:D501 pointing to Lists!$A$2:$A$21
    dv = DataValidation(
        type="list",
        formula1=f"=Lists!$A$2:$A${1 + len(LOCATIONS)}",
        allow_blank=not config.location_required,
        showDropDown=False,
    )
    dv.errorStyle = "stop"
    dv.errorTitle = "Invalid Location"
    dv.error = "Please select a location from the dropdown list."
    data_ws.add_data_validation(dv)
    dv.add(f"D2:D{last_data_row}")

    # Protect data sheet without password (locks headers + column E, allows A2:D501)
    data_ws.protection.sheet = True
    data_ws.protection.enable()

    # Open directly on the data sheet for convenience
    wb.active = data_ws

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
