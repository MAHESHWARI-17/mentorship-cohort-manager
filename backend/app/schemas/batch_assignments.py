from datetime import datetime

from pydantic import BaseModel, Field


class BatchAssignmentCreate(BaseModel):
    batchId: str
    title: str = Field(min_length=1, max_length=160)
    instructions: str = Field(min_length=1, max_length=10000)
    dueAt: datetime


class BatchAssignmentGrade(BaseModel):
    score: float = Field(ge=0, le=10)
