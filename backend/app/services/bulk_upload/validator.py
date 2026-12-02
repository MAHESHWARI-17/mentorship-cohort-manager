"""Row-level validation for bulk upload preview and revalidation on confirm."""
from typing import Dict, List, Tuple
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import EmailStr, TypeAdapter, ValidationError

from app.core.locations import get_timezone
from app.schemas.identity_validation import validate_employee_id_format, validate_mphasis_email_format
from app.services.bulk_upload.config import BulkKindConfig
from app.services.bulk_upload.parser import ParsedRow
from app.services.identity_service import find_identity_conflicts

_EMAIL_ADAPTER = TypeAdapter(EmailStr)

FORMULA_PREFIXES = ("=", "+", "-", "@")
MAX_NAME_LENGTH = 100


def _starts_with_formula(raw: str) -> bool:
    stripped = raw.lstrip()
    return bool(stripped) and stripped.startswith(FORMULA_PREFIXES)


def _err(field: str, code: str, message: str) -> dict:
    return {"field": field, "code": code, "message": message}


async def validate_parsed_rows(
    db: AsyncIOMotorDatabase,
    parsed_rows: List[ParsedRow],
    config: BulkKindConfig,
) -> List[dict]:
    staged: List[dict] = []
    first_email_row: Dict[str, int] = {}
    first_emp_row: Dict[str, int] = {}

    candidate_emails: List[str] = []
    candidate_emp_ids: List[str] = []

    for row in parsed_rows:
        errors: List[dict] = []

        raw_fields = (
            ("name", row.name_raw),
            ("email", row.email_raw),
            ("employeeId", row.employee_id_raw),
            ("location", row.location_raw),
            ("timezone", row.timezone_raw),
        )
        formula_fields = set()
        for field_name, raw_val in raw_fields:
            if _starts_with_formula(raw_val):
                formula_fields.add(field_name)
                errors.append(
                    _err(field_name, "FORMULA_INJECTION", "Cell value cannot start with =, +, -, or @")
                )

        name = row.name_raw.strip()
        email = row.email_raw.strip().lower()
        employee_id = row.employee_id_raw.strip()
        location = row.location_raw.strip()
        uploaded_timezone = row.timezone_raw.strip()

        # Example placeholder row rejection
        if email and email.casefold() == config.example_email:
            errors.append(
                _err("email", "EXAMPLE_ROW", "Example placeholder row must be replaced or removed")
            )

        # Name
        if "name" not in formula_fields:
            if not name:
                errors.append(_err("name", "REQUIRED", "Full name is required"))
            elif len(name) > MAX_NAME_LENGTH:
                errors.append(_err("name", "NAME_TOO_LONG", f"Full name must be at most {MAX_NAME_LENGTH} characters"))

        # Email
        email_valid = False
        if "email" not in formula_fields:
            if not email:
                errors.append(_err("email", "REQUIRED", "Email is required"))
            else:
                try:
                    email = validate_mphasis_email_format(email)
                    _EMAIL_ADAPTER.validate_python(email)
                    email_valid = True
                except (ValueError, ValidationError) as exc:
                    msg = str(exc) if isinstance(exc, ValueError) else "Invalid email address format"
                    errors.append(_err("email", "INVALID_EMAIL", msg))

        # Employee ID
        emp_valid = False
        if "employeeId" not in formula_fields:
            if not employee_id:
                errors.append(_err("employeeId", "REQUIRED", "Employee ID is required"))
            elif row.employee_id_numeric_short:
                errors.append(
                    _err(
                        "employeeId",
                        "INVALID_EMPLOYEE_ID",
                        "Employee ID must be exactly 7 digits (Excel dropped leading zeros — format the column as Text)",
                    )
                )
            else:
                try:
                    employee_id = validate_employee_id_format(employee_id)
                    emp_valid = True
                except ValueError as exc:
                    errors.append(_err("employeeId", "INVALID_EMPLOYEE_ID", str(exc)))

        # Location and server-derived Timezone
        final_location = None
        final_timezone = None
        if "location" not in formula_fields:
            if not location:
                if config.location_required:
                    errors.append(_err("location", "REQUIRED", "Location is required"))
                elif uploaded_timezone and "timezone" not in formula_fields:
                    errors.append(
                        _err(
                            "timezone",
                            "TIMEZONE_WITHOUT_LOCATION",
                            "Time zone cannot be provided without a location",
                        )
                    )
            else:
                derived_tz = get_timezone(location)
                if derived_tz is None:
                    errors.append(
                        _err("location", "INVALID_LOCATION", "Location must match one of the supported cities")
                    )
                else:
                    final_location = location
                    final_timezone = derived_tz
                    if uploaded_timezone and "timezone" not in formula_fields and uploaded_timezone != derived_tz:
                        errors.append(
                            _err(
                                "timezone",
                                "TIMEZONE_MISMATCH",
                                f"Time zone does not match location (expected {derived_tz})",
                            )
                        )

        # Validate full create_schema syntax (e.g. EmailStr local-part check) when basic checks pass
        if name and email_valid and emp_valid and (final_location or not config.location_required):
            try:
                config.create_schema(
                    name=name,
                    email=email,
                    employeeId=employee_id,
                    location=final_location,
                    timezone=final_timezone,
                )
            except ValidationError as exc:
                for err_item in exc.errors():
                    loc = str(err_item["loc"][0]) if err_item.get("loc") else "email"
                    if not any(e["field"] == loc for e in errors):
                        errors.append(_err(loc, "VALIDATION_ERROR", err_item.get("msg", "Invalid value")))

        # In-file duplicates (case-insensitive)
        if email:
            email_key = email.casefold()
            if email_key in first_email_row:
                errors.append(
                    _err("email", "DUPLICATE_IN_FILE", f"Duplicate of row {first_email_row[email_key]}")
                )
            else:
                first_email_row[email_key] = row.row_number
                candidate_emails.append(email_key)

        if employee_id:
            emp_key = employee_id.casefold()
            if emp_key in first_emp_row:
                errors.append(
                    _err("employeeId", "DUPLICATE_IN_FILE", f"Duplicate of row {first_emp_row[emp_key]}")
                )
            else:
                first_emp_row[emp_key] = row.row_number
                candidate_emp_ids.append(emp_key)

        staged.append(
            {
                "rowNumber": row.row_number,
                "name": name,
                "email": email,
                "employeeId": employee_id,
                "location": final_location if final_location is not None else (location or None),
                "timezone": final_timezone if final_timezone is not None else (uploaded_timezone or None),
                "status": "valid" if not errors else "invalid",
                "errors": errors,
            }
        )

    # ONE batched DB lookup per field
    conflicting_emails, conflicting_emp_ids = await find_identity_conflicts(
        db, candidate_emails, candidate_emp_ids
    )

    for staged_row in staged:
        email_val = (staged_row.get("email") or "").casefold()
        emp_val = (staged_row.get("employeeId") or "").casefold()

        if email_val and email_val in conflicting_emails:
            staged_row["errors"].append(
                _err("email", "ALREADY_EXISTS", "This email is already used by another person")
            )
        if emp_val and emp_val in conflicting_emp_ids:
            staged_row["errors"].append(
                _err("employeeId", "ALREADY_EXISTS", "This employee ID is already used by another person")
            )
        staged_row["status"] = "valid" if not staged_row["errors"] else "invalid"

    return staged


async def revalidate_staged_rows(
    db: AsyncIOMotorDatabase,
    rows: List[dict],
) -> Tuple[List[dict], bool]:
    """Re-run in-file and database conflict checks before confirm.

    Returns (updated_rows, changed_to_invalid).
    """
    valid_rows = [r for r in rows if r.get("status") == "valid"]
    emails = [(r.get("email") or "").casefold() for r in valid_rows if r.get("email")]
    emp_ids = [(r.get("employeeId") or "").casefold() for r in valid_rows if r.get("employeeId")]

    conflicting_emails, conflicting_emp_ids = await find_identity_conflicts(db, emails, emp_ids)

    seen_emails: Dict[str, int] = {}
    seen_emps: Dict[str, int] = {}
    changed_to_invalid = False
    refreshed: List[dict] = []

    for r in rows:
        row_copy = {**r, "errors": list(r.get("errors") or [])}
        if row_copy.get("status") == "valid":
            row_num = row_copy["rowNumber"]
            email_key = (row_copy.get("email") or "").casefold()
            emp_key = (row_copy.get("employeeId") or "").casefold()

            if email_key:
                if email_key in seen_emails:
                    row_copy["errors"].append(
                        _err("email", "DUPLICATE_IN_FILE", f"Duplicate of row {seen_emails[email_key]}")
                    )
                else:
                    seen_emails[email_key] = row_num
                if email_key in conflicting_emails:
                    row_copy["errors"].append(
                        _err("email", "ALREADY_EXISTS", "This email is already used by another person")
                    )

            if emp_key:
                if emp_key in seen_emps:
                    row_copy["errors"].append(
                        _err("employeeId", "DUPLICATE_IN_FILE", f"Duplicate of row {seen_emps[emp_key]}")
                    )
                else:
                    seen_emps[emp_key] = row_num
                if emp_key in conflicting_emp_ids:
                    row_copy["errors"].append(
                        _err("employeeId", "ALREADY_EXISTS", "This employee ID is already used by another person")
                    )

            if row_copy["errors"]:
                row_copy["status"] = "invalid"
                changed_to_invalid = True

        refreshed.append(row_copy)

    return refreshed, changed_to_invalid
