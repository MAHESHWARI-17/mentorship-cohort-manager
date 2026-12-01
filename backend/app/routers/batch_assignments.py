from app.core.readonly import require_open, require_resource_open
from datetime import datetime, timezone
from urllib.parse import quote

from bson import Binary, ObjectId
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from fastapi.responses import Response

from app.core.db import get_database
from app.core.deps import ensure_mentor_cohort_access, require_admin, require_mentor
from app.schemas.batch_assignments import BatchAssignmentCreate, BatchAssignmentGrade


router = APIRouter(prefix="/batch-assignments", tags=["Batch Assignments"])
MAX_ASSIGNMENT_FILE_BYTES = 10 * 1024 * 1024


@router.get("/admin/cohorts/{cohort_id}")
async def list_cohort_assignment_report(
    cohort_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    _current_user: dict = Depends(require_admin),
):
    """Return one report row per assignment and batch trainee for admin reports."""
    cohort_refs = [cohort_id]
    try:
        cohort_refs.append(ObjectId(cohort_id))
    except Exception:
        pass

    batches = await db.batches.find({"cohortId": {"$in": cohort_refs}}).to_list(None)
    batch_ids = [str(batch["_id"]) for batch in batches]
    if not batch_ids:
        return []

    assignments = await db.batchAssignments.find({
        "$or": [
            {"cohortId": cohort_id},
            {"batchId": {"$in": batch_ids}},
        ]
    }).sort("dueAt", 1).to_list(None)
    trainee_ids = list({str(trainee_id) for batch in batches for trainee_id in (batch.get("traineeIds") or [])})
    trainee_refs = list(trainee_ids)
    trainee_oids = []
    for trainee_id in trainee_ids:
        try:
            trainee_oid = ObjectId(trainee_id)
            trainee_oids.append(trainee_oid)
            trainee_refs.append(trainee_oid)
        except Exception:
            continue
    trainees = await db.trainees.find({"_id": {"$in": trainee_refs}}).to_list(None) if trainee_refs else []
    trainee_map = {str(trainee["_id"]): trainee for trainee in trainees}

    mentor_refs = []
    mentor_oids = []
    for batch in batches:
        mentor_id = batch.get("mentorId")
        if mentor_id is not None:
            mentor_refs.append(str(mentor_id))
            if isinstance(mentor_id, ObjectId):
                mentor_oids.append(mentor_id)
            else:
                try:
                    mentor_oids.append(ObjectId(str(mentor_id)))
                except Exception:
                    pass
    mentor_query = []
    if mentor_refs:
        mentor_query.append({"userId": {"$in": mentor_refs}})
    if mentor_oids:
        mentor_query.append({"_id": {"$in": mentor_oids}})
    mentors = await db.mentors.find({"$or": mentor_query}).to_list(None) if mentor_query else []
    mentor_map = {str(mentor.get("userId")): mentor for mentor in mentors if mentor.get("userId")}
    mentor_map.update({str(mentor["_id"]): mentor for mentor in mentors})
    batch_map = {str(batch["_id"]): batch for batch in batches}

    rows = []
    for assignment in assignments:
        assignment_id = str(assignment["_id"])
        batch = batch_map.get(str(assignment.get("batchId")))
        if not batch:
            continue
        mentor = mentor_map.get(str(batch.get("mentorId")), {})
        roster_ids = [str(value) for value in (batch.get("traineeIds") or [])] or [None]
        grades = assignment.get("grades") or {}
        files = assignment.get("files") or {}
        for trainee_id in roster_ids:
            trainee = trainee_map.get(trainee_id, {}) if trainee_id else {}
            grade = grades.get(trainee_id, {}) if trainee_id else {}
            file_info = files.get(trainee_id, {}) if trainee_id else {}
            rows.append({
                "assignmentId": assignment_id,
                "title": assignment.get("title", ""),
                "instructions": assignment.get("instructions", ""),
                "dueAt": assignment.get("dueAt"),
                "createdAt": assignment.get("createdAt"),
                "maxScore": assignment.get("maxScore", 10),
                "batchId": str(batch["_id"]),
                "batchName": batch.get("name", assignment.get("batchName", "")),
                "mentorName": mentor.get("name", ""),
                "traineeId": trainee_id or "",
                "traineeName": trainee.get("name", ""),
                "traineeEmployeeId": trainee.get("employeeId", ""),
                "traineeEmail": trainee.get("email", ""),
                "score": grade.get("score"),
                "gradedAt": grade.get("gradedAt"),
                "fileName": file_info.get("filename", ""),
                "fileSize": file_info.get("size", 0),
                "fileUploadedAt": file_info.get("uploadedAt"),
            })
    return rows


async def _owned_batch(db: AsyncIOMotorDatabase, batch_id: str, user: dict, allow_closed: bool = False) -> dict:
    try:
        batch = await db.batches.find_one({"_id": ObjectId(batch_id)})
    except Exception:
        batch = None
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    if str(batch.get("mentorId")) != str(user["id"]):
        raise HTTPException(status_code=403, detail="You can only manage assignments for your own batches")
    cohort_id = str(batch.get("cohortId", ""))
    await ensure_mentor_cohort_access(db, user, cohort_id)
    if not allow_closed and batch.get("status") in {"archived", "completed"}:
        raise HTTPException(status_code=400, detail="Assignments cannot be managed for a completed or archived batch")
    return batch


@router.get("")
async def list_batch_assignments(
    batch_id: str = Query(...),
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_mentor),
):
    await _owned_batch(db, batch_id, current_user, allow_closed=True)
    rows = await db.batchAssignments.find({"batchId": batch_id}).sort("dueAt", 1).to_list(None)
    for row in rows:
        row["id"] = str(row.pop("_id"))
    return rows


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_batch_assignment(
    data: BatchAssignmentCreate,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_mentor),
):
    await require_resource_open(db, "batches", data.batchId)
    batch = await _owned_batch(db, data.batchId, current_user)
    due_at = data.dueAt
    if due_at.tzinfo is None:
        due_at = due_at.replace(tzinfo=timezone.utc)
    if due_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail="The assignment deadline must be in the future")
    now = datetime.now(timezone.utc)
    document = {
        "batchId": data.batchId,
        "batchName": batch.get("name"),
        "cohortId": str(batch.get("cohortId")),
        "mentorId": str(current_user["id"]),
        "title": data.title.strip(),
        "instructions": data.instructions.strip(),
        "dueAt": due_at,
        "maxScore": 10,
        "grades": {},
        "createdAt": now,
        "updatedAt": now,
    }
    result = await db.batchAssignments.insert_one(document)
    from app.integrations.service import provision
    await provision(db, cohort=document["cohortId"], mentor=document["mentorId"], batch=document["batchId"], assignment=result.inserted_id)
    document["id"] = str(result.inserted_id)
    document.pop("_id", None)
    return document


@router.put("/{assignment_id}/grades/{trainee_id}")
async def grade_batch_assignment(
    assignment_id: str,
    trainee_id: str,
    grade: BatchAssignmentGrade,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_mentor),
):
    await require_resource_open(db, "trainees", trainee_id)
    await require_resource_open(db, "batchAssignments", assignment_id)
    try:
        assignment = await db.batchAssignments.find_one({"_id": ObjectId(assignment_id)})
        trainee_oid = ObjectId(trainee_id)
    except Exception:
        assignment = None
        trainee_oid = None
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    batch = await _owned_batch(db, assignment["batchId"], current_user, allow_closed=True)
    if not trainee_oid or trainee_oid not in batch.get("traineeIds", []) and trainee_id not in batch.get("traineeIds", []):
        raise HTTPException(status_code=404, detail="Trainee is not in this batch")
    now = datetime.now(timezone.utc)
    await db.batchAssignments.update_one(
        {"_id": assignment["_id"]},
        {"$set": {f"grades.{trainee_id}": {"score": grade.score, "gradedAt": now}, "updatedAt": now}},
    )
    updated = await db.batchAssignments.find_one({"_id": assignment["_id"]})
    updated["id"] = str(updated.pop("_id"))
    return updated


@router.post("/{assignment_id}/files/{trainee_id}")
async def upload_assignment_file(
    assignment_id: str,
    trainee_id: str,
    file: UploadFile = File(...),
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_mentor),
):
    await require_resource_open(db, "trainees", trainee_id)
    await require_resource_open(db, "batchAssignments", assignment_id)
    try:
        assignment = await db.batchAssignments.find_one({"_id": ObjectId(assignment_id)})
        trainee_oid = ObjectId(trainee_id)
    except Exception:
        assignment = None
        trainee_oid = None
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    batch = await _owned_batch(db, assignment["batchId"], current_user, allow_closed=True)
    if not trainee_oid or (trainee_oid not in batch.get("traineeIds", []) and trainee_id not in batch.get("traineeIds", [])):
        raise HTTPException(status_code=404, detail="Trainee is not in this batch")
    content = await file.read(MAX_ASSIGNMENT_FILE_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Choose a non-empty file")
    if len(content) > MAX_ASSIGNMENT_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Assignment files must be 10 MB or smaller")

    now = datetime.now(timezone.utc)
    filename = (file.filename or "assignment-file").replace("\\", "/").split("/")[-1][:255]
    metadata = {
        "filename": filename,
        "contentType": file.content_type or "application/octet-stream",
        "size": len(content),
        "uploadedAt": now,
    }
    key = {"assignmentId": assignment_id, "traineeId": trainee_id}
    await db.batchAssignmentFiles.update_one(
        key,
        {"$set": {**metadata, "fileData": Binary(content)}},
        upsert=True,
    )
    await db.batchAssignments.update_one(
        {"_id": assignment["_id"]},
        {"$set": {f"files.{trainee_id}": metadata, "updatedAt": now}},
    )
    return {"traineeId": trainee_id, **metadata}


@router.get("/{assignment_id}/files/{trainee_id}")
async def download_assignment_file(
    assignment_id: str,
    trainee_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_mentor),
):
    try:
        assignment = await db.batchAssignments.find_one({"_id": ObjectId(assignment_id)})
    except Exception:
        assignment = None
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    await _owned_batch(db, assignment["batchId"], current_user, allow_closed=True)
    record = await db.batchAssignmentFiles.find_one({"assignmentId": assignment_id, "traineeId": trainee_id})
    if not record:
        raise HTTPException(status_code=404, detail="No file uploaded for this trainee")
    filename = record.get("filename") or "assignment-file"
    return Response(
        content=bytes(record.get("fileData") or b""),
        media_type=record.get("contentType") or "application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.delete("/{assignment_id}/files/{trainee_id}")
async def remove_assignment_file(
    assignment_id: str,
    trainee_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_mentor),
):
    await require_resource_open(db, "trainees", trainee_id)
    await require_resource_open(db, "batchAssignments", assignment_id)
    try:
        assignment = await db.batchAssignments.find_one({"_id": ObjectId(assignment_id)})
    except Exception:
        assignment = None
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    await _owned_batch(db, assignment["batchId"], current_user, allow_closed=True)
    await db.batchAssignmentFiles.delete_one({"assignmentId": assignment_id, "traineeId": trainee_id})
    await db.batchAssignments.update_one(
        {"_id": assignment["_id"]},
        {"$unset": {f"files.{trainee_id}": ""}, "$set": {"updatedAt": datetime.now(timezone.utc)}},
    )
    return {"success": True, "assignmentId": assignment_id, "traineeId": trainee_id}


@router.delete("/{assignment_id}")
async def delete_batch_assignment(
    assignment_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(require_mentor),
):
    await require_resource_open(db, "batchAssignments", assignment_id)
    try:
        assignment = await db.batchAssignments.find_one({"_id": ObjectId(assignment_id)})
    except Exception:
        assignment = None
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    await _owned_batch(db, assignment["batchId"], current_user, allow_closed=True)
    await db.batchAssignments.delete_one({"_id": assignment["_id"]})
    await db.batchAssignmentFiles.delete_many({"assignmentId": assignment_id})
    return {"success": True, "id": assignment_id}
