from pydantic import BaseModel, Field, field_validator
from typing import List, Optional
from datetime import datetime
from enum import Enum

# Training
class CourseBase(BaseModel):
    courseId: Optional[str] = None
    title: str
    description: Optional[str] = ""
    durationHrs: float = 1.0

class CourseInPlan(CourseBase):
    courseId: Optional[str] = None

class WeekBase(BaseModel):
    weekNumber: int
    title: str
    isBuffer: Optional[bool] = False
    courses: List[CourseBase] = []

class WeekInPlan(BaseModel):
    weekNumber: int
    title: str
    isBuffer: Optional[bool] = False
    courses: List[CourseInPlan] = []

class TalentNextCourseAssignment(BaseModel):
    courseId: str
    isMandatory: bool = True

class TrainingTemplateCreate(BaseModel):
    name: str
    totalWeeks: int
    weeks: List[WeekBase] = []
    talentnextCourses: List[TalentNextCourseAssignment] = []

class TrainingTemplateResponse(TrainingTemplateCreate):
    id: str
    createdAt: datetime

class CohortTrainingPlanResponse(BaseModel):
    id: str
    cohortId: str
    name: str
    totalWeeks: int
    coreWeeks: Optional[int] = None
    bufferWeeks: Optional[int] = None
    weeks: List[WeekInPlan] = []
    talentnextCourses: List[TalentNextCourseAssignment] = []
    createdAt: datetime

# Feedback
class FieldType(str, Enum):
    RATING = "rating"
    TEXT = "text"
    SELECT = "select"

def normalize_select_options(options) -> list[str]:
    if isinstance(options, str):
        options = [options]
    if not isinstance(options, list):
        return []
    return list(dict.fromkeys(
        option.strip()
        for value in options if isinstance(value, str)
        for option in value.split(",") if option.strip()
    ))


def normalize_feedback_fields(fields: list[dict]) -> list[dict]:
    return [
        {**field, "options": normalize_select_options(field.get("options"))}
        if field.get("type") == FieldType.SELECT else field
        for field in fields
    ]


class FeedbackField(BaseModel):
    key: str
    label: str
    type: FieldType
    options: List[str] = []
    required: bool = True

    @field_validator("options", mode="before")
    @classmethod
    def normalize_options(cls, value):
        return normalize_select_options(value)

class FeedbackTemplateCreate(BaseModel):
    name: str
    fields: List[FeedbackField] = []

class FeedbackTemplateResponse(FeedbackTemplateCreate):
    id: str
    createdAt: datetime

class CohortFeedbackFormResponse(BaseModel):
    id: str
    cohortId: str
    name: str
    fields: List[FeedbackField] = []
    createdAt: datetime
