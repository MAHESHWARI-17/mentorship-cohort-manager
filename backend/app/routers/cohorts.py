from app.core.readonly import require_open, require_resource_open
from fastapi import APIRouter, Depends, Query, HTTPException, status
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from app.core.db import get_database
from app.core.deps import require_admin, require_any_authenticated, ensure_mentor_cohort_access
from app.services.cohort_service import CohortService
from app.schemas.cohorts import (
    CohortCreate, CohortUpdate, CohortStatusUpdate, CohortConfigureRequest,
    CohortResponse, ExtendTimelineRequest, UpdatePlanRequest, UpdateFeedbackFormRequest
)
from app.schemas.common import PaginatedResponse
from app.schemas.templates import normalize_feedback_fields

router = APIRouter(prefix="/cohorts", tags=["Cohorts"])

@router.post("", response_model=CohortResponse)
async def create_cohort(
    data: CohortCreate,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_admin)
):
    result = await CohortService.create_cohort(db, data, current_user["id"])
    from app.integrations.service import provision
    await provision(db, cohort=result.id if hasattr(result, "id") else result["id"])
    return result

@router.get("", response_model=PaginatedResponse[CohortResponse])
async def list_cohorts(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_any_authenticated)
):
    allowed_cohort_ids = None
    if current_user.get("role") == "mentor":
        profile = await db.mentors.find_one({"userId": current_user["id"]})
        allowed_cohort_ids = [str(value) for value in ((profile or {}).get("cohortIds") or ([profile.get("cohortId")] if profile and profile.get("cohortId") else []))]
        allowed_cohort_ids = [cid for cid in allowed_cohort_ids if (profile.get("cohortAccess") or {}).get(cid, True)]
    return await CohortService.get_cohorts(db, page, limit, allowed_cohort_ids)

@router.get("/{cohort_id}", response_model=CohortResponse)
async def get_cohort(
    cohort_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_any_authenticated)
):
    await ensure_mentor_cohort_access(db, current_user, cohort_id)
    return await CohortService.get_cohort_by_id(db, cohort_id)

@router.get("/{cohort_id}/leadership-evaluations")
async def get_cohort_leadership_evaluations(
    cohort_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_admin)
):
    try:
        cohort_oid = ObjectId(cohort_id)
    except Exception:
        raise HTTPException(status_code=404, detail="Cohort not found")
    if not await db.cohorts.find_one({"_id": cohort_oid}, {"_id": 1}):
        raise HTTPException(status_code=404, detail="Cohort not found")
    evaluations = await db.mentorEvaluations.find({"cohortId": cohort_id}).sort("submittedAt", -1).to_list(None)
    for evaluation in evaluations:
        evaluation["id"] = str(evaluation.pop("_id"))
    return evaluations

@router.put("/{cohort_id}", response_model=CohortResponse)
async def update_cohort(
    cohort_id: str,
    data: CohortUpdate,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_admin)
):
    await require_open(db, cohort_id)
    return await CohortService.update_cohort(db, cohort_id, data)

@router.delete("/{cohort_id}")
async def delete_cohort(
    cohort_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_admin)
):
    await require_open(db, cohort_id)
    await CohortService.delete_cohort(db, cohort_id)
    return {"success": True, "message": "Cohort and its cohort-specific records deleted"}

@router.patch("/{cohort_id}/status", response_model=CohortResponse)
async def update_cohort_status(
    cohort_id: str,
    data: CohortStatusUpdate,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_admin)
):
    return await CohortService.update_status(db, cohort_id, data.status)

@router.put("/{cohort_id}/configure", response_model=CohortResponse)
async def configure_cohort(
    cohort_id: str,
    data: CohortConfigureRequest,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_admin)
):
    await require_open(db, cohort_id)
    return await CohortService.configure_cohort(db, cohort_id, data)

@router.get("/{cohort_id}/plan")
async def get_cohort_plan(
    cohort_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_any_authenticated)
):
    await ensure_mentor_cohort_access(db, current_user, cohort_id)
    cohort = await CohortService.get_cohort_by_id(db, cohort_id)
    if not cohort.get("trainingPlanId"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No training plan configured for this cohort",
            headers={"code": "PLAN_NOT_CONFIGURED"}
        )
    plan = await db.cohortTrainingPlans.find_one({"_id": ObjectId(cohort["trainingPlanId"])})
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cohort training plan record not found",
            headers={"code": "NOT_FOUND"}
        )
    plan["id"] = str(plan["_id"])
    plan.pop("_id", None)
    weeks = plan.get("weeks", [])
    if "coreWeeks" not in plan:
        plan["coreWeeks"] = sum(1 for w in weeks if not w.get("isBuffer"))
    if "bufferWeeks" not in plan:
        plan["bufferWeeks"] = sum(1 for w in weeks if w.get("isBuffer"))
    return plan

@router.get("/{cohort_id}/feedback-form")
async def get_cohort_feedback_form(
    cohort_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_any_authenticated)
):
    await ensure_mentor_cohort_access(db, current_user, cohort_id)
    cohort = await CohortService.get_cohort_by_id(db, cohort_id)
    if not cohort.get("feedbackFormId"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No feedback form configured for this cohort",
            headers={"code": "FORM_NOT_CONFIGURED"}
        )
    try:
        form_id = ObjectId(cohort["feedbackFormId"])
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Configured feedback form ID is invalid",
            headers={"code": "INVALID_FORM_ID"}
        )
    form = await db.cohortFeedbackForms.find_one({"_id": form_id})
    if not form:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cohort feedback form record not found",
            headers={"code": "NOT_FOUND"}
        )
    form["id"] = str(form["_id"])
    form["fields"] = normalize_feedback_fields(form.get("fields", []))
    form.pop("_id", None)
    return form

@router.put("/{cohort_id}/plan")
async def update_cohort_plan(
    cohort_id: str,
    data: UpdatePlanRequest,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_admin)
):
    await require_open(db, cohort_id)
    return await CohortService.update_cohort_plan(db, cohort_id, data)

@router.post("/{cohort_id}/extend-timeline", response_model=CohortResponse)
async def extend_cohort_timeline(
    cohort_id: str,
    data: ExtendTimelineRequest,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_admin)
):
    await require_open(db, cohort_id)
    return await CohortService.extend_timeline(db, cohort_id, data)

@router.put("/{cohort_id}/feedback-form")
async def update_cohort_feedback_form(
    cohort_id: str,
    data: UpdateFeedbackFormRequest,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_admin)
):
    await require_open(db, cohort_id)
    return await CohortService.update_cohort_feedback_form(db, cohort_id, data)

