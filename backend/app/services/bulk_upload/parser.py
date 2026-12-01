"""Excel (.xlsx) parser with ZIP/XML bomb guards and threadpool execution."""
import io
import zipfile
from dataclasses import dataclass
from typing import Any, List, Optional
import defusedxml.ElementTree as DefusedET
from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from starlette.concurrency import run_in_threadpool

from app.services.bulk_upload.config import BulkKindConfig

MAX_FILE_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024  # 20 MB XML/ZIP expansion guard
MAX_DATA_ROWS = 500


class BulkFileError(Exception):
    def __init__(self, detail: str, code: str, status_code: int = 422, errors: Optional[list] = None):
        super().__init__(detail)
        self.detail = detail
        self.code = code
        self.status_code = status_code
        self.errors = errors


@dataclass
class ParsedRow:
    row_number: int
    name_raw: str
    email_raw: str
    employee_id_raw: str
    location_raw: str
    timezone_raw: str
    employee_id_numeric_short: bool = False


@dataclass
class ParsedWorkbook:
    rows: List[ParsedRow]
    blank_skipped: int


def _cell_to_raw_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value)
    return str(value)


def _is_blank_cell(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def _validate_zip_and_xml(content: bytes) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        raise BulkFileError("Uploaded file is not a valid .xlsx workbook.", "INVALID_FILE_TYPE")

    with zf:
        total_uncompressed = 0
        for info in zf.infolist():
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise BulkFileError("Workbook exceeds maximum uncompressed size limit.", "INVALID_XLSX")
            lower_name = info.filename.lower()
            if lower_name.endswith(".xml") or lower_name.endswith(".rels"):
                try:
                    raw_xml = zf.read(info.filename)
                    DefusedET.fromstring(raw_xml)
                except (DefusedXmlException, DefusedET.ParseError, KeyError, RuntimeError):
                    raise BulkFileError("Workbook contains unsafe or malformed XML.", "INVALID_XLSX")


def _parse_workbook_sync(content: bytes, filename: str, config: BulkKindConfig) -> ParsedWorkbook:
    if not filename.lower().endswith(".xlsx"):
        raise BulkFileError("Only .xlsx files are supported.", "INVALID_FILE_TYPE")
    if len(content) == 0:
        raise BulkFileError("Uploaded file is empty.", "EMPTY_FILE")
    if len(content) > MAX_FILE_BYTES:
        raise BulkFileError("File size exceeds the 2 MB limit.", "FILE_TOO_LARGE")
    if content[:2] != b"PK":
        raise BulkFileError("Uploaded file is not a valid .xlsx workbook.", "INVALID_FILE_TYPE")

    _validate_zip_and_xml(content)

    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True, keep_vba=False)
    except Exception:
        raise BulkFileError("Could not open .xlsx workbook.", "INVALID_XLSX")

    try:
        if config.sheet_name not in wb.sheetnames:
            raise BulkFileError(
                f"Expected sheet '{config.sheet_name}' was not found.",
                "MISSING_SHEET",
            )
        ws = wb[config.sheet_name]
        row_iter = ws.iter_rows(values_only=True)
        try:
            header_row = list(next(row_iter))
        except StopIteration:
            raise BulkFileError("The worksheet is empty and missing headers.", "INVALID_HEADERS")

        # Trim trailing empty header cells
        while header_row and _is_blank_cell(header_row[-1]):
            header_row.pop()

        normalized_headers = [str(h).strip() if h is not None else "" for h in header_row]
        expected_headers = list(config.headers)
        if normalized_headers != expected_headers:
            raise BulkFileError(
                f"Invalid headers. Expected columns: {', '.join(expected_headers)}",
                "INVALID_HEADERS",
            )

        parsed_rows: List[ParsedRow] = []
        blank_skipped = 0
        for row_number, raw_row in enumerate(row_iter, start=2):
            cells = list(raw_row)
            if all(_is_blank_cell(c) for c in cells):
                blank_skipped += 1
                continue

            if len(parsed_rows) >= MAX_DATA_ROWS:
                raise BulkFileError(
                    f"File contains more than {MAX_DATA_ROWS} data rows.",
                    "TOO_MANY_ROWS",
                )

            padded = (cells + [None] * 5)[:5]
            raw_emp = padded[2]
            emp_numeric_short = False
            if isinstance(raw_emp, (int, float)) and not isinstance(raw_emp, bool):
                emp_str = _cell_to_raw_str(raw_emp)
                if emp_str.isdigit() and len(emp_str) < 7:
                    emp_numeric_short = True
            else:
                emp_str = _cell_to_raw_str(raw_emp)

            parsed_rows.append(
                ParsedRow(
                    row_number=row_number,
                    name_raw=_cell_to_raw_str(padded[0]),
                    email_raw=_cell_to_raw_str(padded[1]),
                    employee_id_raw=emp_str,
                    location_raw=_cell_to_raw_str(padded[3]),
                    timezone_raw=_cell_to_raw_str(padded[4]),
                    employee_id_numeric_short=emp_numeric_short,
                )
            )
    finally:
        wb.close()

    return ParsedWorkbook(rows=parsed_rows, blank_skipped=blank_skipped)


async def parse_uploaded_xlsx(content: bytes, filename: str, config: BulkKindConfig) -> ParsedWorkbook:
    return await run_in_threadpool(_parse_workbook_sync, content, filename, config)
