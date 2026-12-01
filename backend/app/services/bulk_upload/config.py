"""Configuration for bulk upload kinds (trainees and mentors)."""
from dataclasses import dataclass
from typing import Tuple, Type
from fastapi import HTTPException, status
from pydantic import BaseModel

from app.core.deps import require_nominator
from app.schemas.nominees import MentorNomineeCreate, TraineeNomineeCreate

# Single authorization constant for all bulk-upload endpoints.
# Currently allows both admin and nominator via require_nominator.
BULK_UPLOAD_ROLES = require_nominator


@dataclass(frozen=True)
class BulkKindConfig:
    kind: str
    singular: str
    sheet_name: str
    headers: Tuple[str, ...]
    collection_name: str
    create_schema: Type[BaseModel]
    location_required: bool
    example_row: Tuple[str, ...]
    example_email: str


BULK_CONFIGS = {
    "trainees": BulkKindConfig(
        kind="trainees",
        singular="trainee",
        sheet_name="Trainees",
        headers=(
            "Full Name *",
            "Email *",
            "Employee ID *",
            "Location *",
            "Time Zone (auto)",
        ),
        collection_name="trainees",
        create_schema=TraineeNomineeCreate,
        location_required=True,
        example_row=(
            "Example Trainee (delete this row)",
            "example.trainee@mphasis.com",
            "0000000",
            "Bengaluru, India",
            "Asia/Kolkata",
        ),
        example_email="example.trainee@mphasis.com",
    ),
    "mentors": BulkKindConfig(
        kind="mentors",
        singular="mentor",
        sheet_name="Mentors",
        headers=(
            "Full Name *",
            "Email *",
            "Employee ID *",
            "Location",
            "Time Zone (auto)",
        ),
        collection_name="mentors",
        create_schema=MentorNomineeCreate,
        location_required=False,
        example_row=(
            "Example Mentor (delete this row)",
            "example.mentor@mphasis.com",
            "0000000",
            "Austin, USA",
            "America/Chicago",
        ),
        example_email="example.mentor@mphasis.com",
    ),
}


def get_bulk_config(kind: str) -> BulkKindConfig:
    cfg = BULK_CONFIGS.get(kind)
    if not cfg:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unsupported bulk upload kind: {kind}",
            headers={"code": "NOT_FOUND"},
        )
    return cfg
