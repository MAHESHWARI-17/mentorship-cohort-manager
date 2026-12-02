from bson import ObjectId
from fastapi import HTTPException

async def require_open(db, cohort_id):
    if cohort_id and ObjectId.is_valid(str(cohort_id)):
        row = await db.cohorts.find_one({"_id": ObjectId(str(cohort_id))})
        if row and row.get("status") == "closed":
            raise HTTPException(409, "This cohort is closed and read-only. Reopen it before making changes.")

async def require_resource_open(db, collection, key):
    if not ObjectId.is_valid(str(key)):
        return
    row = await db[collection].find_one({"_id": ObjectId(str(key))})
    if row:
        await require_open(db, row.get("cohortId"))
        if row.get("batchId"):
            await require_resource_open(db, "batches", row["batchId"])
