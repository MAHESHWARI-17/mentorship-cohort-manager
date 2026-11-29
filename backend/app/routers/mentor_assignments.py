from datetime import datetime, date
from typing import List, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field

from app.core.db import get_database
from app.core.deps import require_roles, ensure_mentor_cohort_access

router = APIRouter(tags=["Cohort Assignments"])
require_mentor_or_admin = require_roles(["mentor", "admin"])
require_admin = require_roles(["admin"])


class AssignmentCreate(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=5000)
    cohortId: str
    targetType: str = "cohort"  # cohort | batches | trainees
    batchIds: List[str] = Field(default_factory=list)
    traineeIds: List[str] = Field(default_factory=list)
    dueDate: date


class CompletionUpdate(BaseModel):
    completed: bool


def oid(value: str):
    try:
        return ObjectId(value)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid ID")


def cohort_values(cohort_id: str):
    values = [cohort_id]
    try:
        values.append(ObjectId(cohort_id))
    except Exception:
        pass
    return values


async def mentor_guard(db, user, cohort_id):
    if user.get("role") == "mentor":
        await ensure_mentor_cohort_access(db, user, cohort_id)


async def get_mentor_scope(db, user, cohort_id):
    """Return this mentor's profile IDs, active assigned trainees and owned batches."""
    profiles = await db.mentors.find({"userId": user["id"]}).to_list(length=None)
    profile_ids = [str(p["_id"]) for p in profiles]
    profile_values = []
    for value in profile_ids:
        profile_values.extend([value, ObjectId(value)])
    trainee_query = {
        "cohortId": {"$in": cohort_values(cohort_id)},
        "status": {"$ne": "dropped_out"},
    }
    if profile_values:
        trainee_query["mentorId"] = {"$in": profile_values}
    else:
        trainee_query["_id"] = {"$exists": False}
    trainees = await db.trainees.find(trainee_query).to_list(length=None)

    mentor_user_values = [user["id"]]
    try:
        mentor_user_values.append(ObjectId(user["id"]))
    except Exception:
        pass
    batches = await db.batches.find({
        "cohortId": {"$in": cohort_values(cohort_id)},
        "mentorId": {"$in": mentor_user_values},
    }).to_list(length=None)
    return profiles, trainees, batches


async def serialize_assignment(db, doc):
    aid = str(doc["_id"])
    rows = await db.assignmentCompletions.find({"assignmentId": aid}).to_list(length=None)
    completed = sum(1 for row in rows if row.get("completed"))
    return {
        "id": aid,
        "title": doc.get("title"),
        "description": doc.get("description", ""),
        "cohortId": doc.get("cohortId"),
        "cohortName": doc.get("cohortName"),
        "targetType": doc.get("targetType", "cohort"),
        "batchIds": doc.get("batchIds", []),
        "batchNames": doc.get("batchNames", []),
        "createdAt": doc.get("createdAt"),
        "dueDate": doc.get("dueDate"),
        "createdBy": doc.get("createdBy"),
        "mentorName": doc.get("mentorName"),
        "recipientCount": len(rows),
        "completedCount": completed,
        "pendingCount": len(rows) - completed,
        "completionPercent": round(completed * 100 / len(rows)) if rows else 0,
    }


@router.get("/mentor/cohorts/{cohort_id}/assignments")
async def list_cohort_assignments(cohort_id: str, db: AsyncIOMotorDatabase = Depends(get_database), user: dict = Depends(require_mentor_or_admin)):
    await mentor_guard(db, user, cohort_id)
    query = {"cohortId": cohort_id}
    if user.get("role") == "mentor":
        query["createdBy"] = user["id"]
    docs = await db.assignments.find(query).sort("createdAt", -1).to_list(length=None)
    return [await serialize_assignment(db, doc) for doc in docs]


@router.post("/mentor/cohorts/{cohort_id}/assignments")
async def create_cohort_assignment(cohort_id: str, payload: AssignmentCreate, db: AsyncIOMotorDatabase = Depends(get_database), user: dict = Depends(require_roles(["mentor"]))):
    if payload.cohortId != cohort_id:
        raise HTTPException(status_code=400, detail="Assignment cohort does not match the selected cohort")
    await mentor_guard(db, user, cohort_id)
    cohort = await db.cohorts.find_one({"_id": oid(cohort_id)})
    if not cohort:
        raise HTTPException(status_code=404, detail="Cohort not found")

    mentor_profiles, assigned_trainees, mentor_batches = await get_mentor_scope(db, user, cohort_id)
    eligible = {str(t["_id"]): t for t in assigned_trainees}
    owned_batch_map = {str(b["_id"]): b for b in mentor_batches}

    if payload.targetType == "cohort":
        # Entire cohort means this mentor's own batches and only their assigned trainees.
        batch_docs = mentor_batches
        batch_ids = [str(b["_id"]) for b in batch_docs]
        batch_names = [b.get("name", "Batch") for b in batch_docs]
        recipient_ids = list(dict.fromkeys(
            str(tid)
            for batch in batch_docs
            for tid in (batch.get("traineeIds") or [])
            if str(tid) in eligible
        ))
    elif payload.targetType == "batches":
        if not payload.batchIds:
            raise HTTPException(status_code=400, detail="Select at least one batch")
        if any(batch_id not in owned_batch_map for batch_id in payload.batchIds):
            raise HTTPException(status_code=403, detail="You can only select batches created by you in this cohort")
        batch_docs = [owned_batch_map[batch_id] for batch_id in dict.fromkeys(payload.batchIds)]
        batch_ids = [str(b["_id"]) for b in batch_docs]
        batch_names = [b.get("name", "Batch") for b in batch_docs]
        recipient_ids = list(dict.fromkeys(
            str(tid)
            for batch in batch_docs
            for tid in (batch.get("traineeIds") or [])
            if str(tid) in eligible
        ))
    elif payload.targetType == "trainees":
        if not payload.traineeIds:
            raise HTTPException(status_code=400, detail="Select at least one trainee")
        if any(tid not in eligible for tid in payload.traineeIds):
            raise HTTPException(status_code=403, detail="You can only assign work to trainees assigned to you in this cohort")
        batch_docs = mentor_batches
        batch_ids, batch_names = [], []
        recipient_ids = list(dict.fromkeys(payload.traineeIds))
    else:
        raise HTTPException(status_code=400, detail="Invalid assignment target")

    if not recipient_ids:
        raise HTTPException(status_code=400, detail="No trainees assigned to you are available in your batches for this assignment")

    now = datetime.utcnow()
    mentor_profile = next((p for p in mentor_profiles if cohort_id in [str(x) for x in (p.get("cohortIds") or [p.get("cohortId")]) if x]), {})
    assignment_doc = {
        "title": payload.title.strip(),
        "description": payload.description.strip(),
        "cohortId": cohort_id,
        "cohortName": cohort.get("name", ""),
        "targetType": payload.targetType,
        "batchIds": batch_ids,
        "batchNames": batch_names,
        "dueDate": datetime.combine(payload.dueDate, datetime.min.time()),
        "createdAt": now,
        "createdBy": user["id"],
        "mentorName": user.get("name") or mentor_profile.get("name", "Mentor"),
    }
    result = await db.assignments.insert_one(assignment_doc)

    completion_docs = []
    for trainee_id in recipient_ids:
        trainee = eligible[trainee_id]
        trainee_batch = next((b for b in batch_docs if trainee_id in [str(x) for x in (b.get("traineeIds") or [])]), None)
        completion_docs.append({
            "assignmentId": str(result.inserted_id),
            "cohortId": cohort_id,
            "traineeId": trainee_id,
            "traineeName": trainee.get("name", ""),
            "employeeId": trainee.get("employeeId", ""),
            "batchId": str(trainee_batch["_id"]) if trainee_batch else None,
            "batchName": trainee_batch.get("name", "Unassigned") if trainee_batch else "Unassigned",
            "completed": False,
            "completedAt": None,
            "updatedAt": now,
            "updatedBy": user["id"],
            "history": [],
        })
    await db.assignmentCompletions.insert_many(completion_docs)
    created = await db.assignments.find_one({"_id": result.inserted_id})
    return await serialize_assignment(db, created)


@router.get("/mentor/assignments/{assignment_id}")
async def get_assignment_detail(assignment_id: str, db: AsyncIOMotorDatabase = Depends(get_database), user: dict = Depends(require_mentor_or_admin)):
    doc = await db.assignments.find_one({"_id": oid(assignment_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Assignment not found")
    await mentor_guard(db, user, doc["cohortId"])
    if user.get("role") == "mentor" and doc.get("createdBy") != user.get("id"):
        raise HTTPException(status_code=403, detail="You can only view assignments created by you")
    result = await serialize_assignment(db, doc)
    result["trainees"] = await db.assignmentCompletions.find({"assignmentId": assignment_id}).sort([("batchName", 1), ("traineeName", 1)]).to_list(length=None)
    for row in result["trainees"]:
        row["id"] = str(row.pop("_id"))
    return result


@router.patch("/mentor/assignments/{assignment_id}/trainees/{trainee_id}")
async def update_assignment_completion(assignment_id: str, trainee_id: str, payload: CompletionUpdate, db: AsyncIOMotorDatabase = Depends(get_database), user: dict = Depends(require_roles(["mentor"]))):
    doc = await db.assignments.find_one({"_id": oid(assignment_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Assignment not found")
    await mentor_guard(db, user, doc["cohortId"])
    if doc.get("createdBy") != user.get("id"):
        raise HTTPException(status_code=403, detail="Only the assignment creator can update completion")
    row = await db.assignmentCompletions.find_one({"assignmentId": assignment_id, "traineeId": trainee_id})
    if not row:
        raise HTTPException(status_code=404, detail="Trainee is not assigned this assignment")
    now = datetime.utcnow()
    history = row.get("history", []) + [{"completed": payload.completed, "changedAt": now, "changedBy": user["id"]}]
    await db.assignmentCompletions.update_one({"_id": row["_id"]}, {"$set": {"completed": payload.completed, "completedAt": now if payload.completed else None, "updatedAt": now, "updatedBy": user["id"], "history": history}})
    return {"success": True, "traineeId": trainee_id, "completed": payload.completed, "completedAt": now if payload.completed else None}


async def bulk_update(db, rows, completed, user_id):
    now = datetime.utcnow()
    for row in rows:
        history = row.get("history", []) + [{"completed": completed, "changedAt": now, "changedBy": user_id, "bulk": True}]
        await db.assignmentCompletions.update_one({"_id": row["_id"]}, {"$set": {"completed": completed, "completedAt": now if completed else None, "updatedAt": now, "updatedBy": user_id, "history": history}})
    return {"success": True, "updatedCount": len(rows)}


@router.post("/mentor/assignments/{assignment_id}/batches/{batch_id}/complete")
async def mark_batch_completion(assignment_id: str, batch_id: str, payload: CompletionUpdate, db: AsyncIOMotorDatabase = Depends(get_database), user: dict = Depends(require_roles(["mentor"]))):
    doc = await db.assignments.find_one({"_id": oid(assignment_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Assignment not found")
    await mentor_guard(db, user, doc["cohortId"])
    if doc.get("createdBy") != user.get("id"):
        raise HTTPException(status_code=403, detail="Only the assignment creator can update completion")
    rows = await db.assignmentCompletions.find({"assignmentId": assignment_id, "batchId": batch_id}).to_list(length=None)
    return await bulk_update(db, rows, payload.completed, user["id"])


@router.post("/mentor/assignments/{assignment_id}/complete-all")
async def mark_assignment_completion(assignment_id: str, payload: CompletionUpdate, db: AsyncIOMotorDatabase = Depends(get_database), user: dict = Depends(require_roles(["mentor"]))):
    doc = await db.assignments.find_one({"_id": oid(assignment_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Assignment not found")
    await mentor_guard(db, user, doc["cohortId"])
    if doc.get("createdBy") != user.get("id"):
        raise HTTPException(status_code=403, detail="Only the assignment creator can update completion")
    rows = await db.assignmentCompletions.find({"assignmentId": assignment_id}).to_list(length=None)
    return await bulk_update(db, rows, payload.completed, user["id"])


@router.delete("/mentor/assignments/{assignment_id}")
async def delete_assignment(assignment_id: str, db: AsyncIOMotorDatabase = Depends(get_database), user: dict = Depends(require_roles(["mentor"]))):
    doc = await db.assignments.find_one({"_id": oid(assignment_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Assignment not found")
    await mentor_guard(db, user, doc["cohortId"])
    if doc.get("createdBy") != user.get("id"):
        raise HTTPException(status_code=403, detail="Only the assignment creator can delete this assignment")
    await db.assignmentCompletions.delete_many({"assignmentId": assignment_id})
    await db.assignments.delete_one({"_id": doc["_id"]})
    return {"success": True, "deletedAssignmentId": assignment_id}


@router.get("/admin/reports/assignments")
async def admin_assignment_report(cohort_id: Optional[str] = None, db: AsyncIOMotorDatabase = Depends(get_database), user: dict = Depends(require_admin)):
    query = {"cohortId": cohort_id} if cohort_id else {}
    docs = await db.assignments.find(query).sort("createdAt", -1).to_list(length=None)
    results = []
    for doc in docs:
        item = await serialize_assignment(db, doc)
        rows = await db.assignmentCompletions.find({"assignmentId": item["id"]}).sort([("batchName", 1), ("traineeName", 1)]).to_list(length=None)
        item["trainees"] = [{"traineeName": r.get("traineeName"), "employeeId": r.get("employeeId"), "batchName": r.get("batchName"), "completed": r.get("completed"), "completedAt": r.get("completedAt")} for r in rows]
        results.append(item)
    return {"assignments": results, "totalAssignments": len(results), "totalRecipients": sum(x["recipientCount"] for x in results), "completed": sum(x["completedCount"] for x in results), "pending": sum(x["pendingCount"] for x in results)}
