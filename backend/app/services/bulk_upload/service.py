"""Bulk upload preview, confirmation with rollback compensation, and error reports."""
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Tuple
from bson import ObjectId
from fastapi import HTTPException, UploadFile, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument

from app.services.bulk_upload.config import get_bulk_config
from app.services.bulk_upload.error_report import build_error_report_bytes
from app.services.bulk_upload.parser import MAX_FILE_BYTES, BulkFileError, parse_uploaded_xlsx
from app.services.bulk_upload.template import build_template_bytes
from app.services.bulk_upload.validator import revalidate_staged_rows, validate_parsed_rows
from app.services.identity_service import (
    backfill_existing_person_identity_claims,
    claim_person_identities_bulk,
)
from app.services.nomination_service import NominationService

PREVIEW_TTL_HOURS = 1


class BulkRevalidationError(Exception):
    def __init__(self, summary: dict, rows: list):
        super().__init__("Some rows became invalid before confirmation")
        self.summary = summary
        self.rows = rows


class BulkUploadService:
    @staticmethod
    def build_template(kind: str) -> Tuple[bytes, str]:
        config = get_bulk_config(kind)
        content = build_template_bytes(config)
        filename = f"{kind}-bulk-upload-template.xlsx"
        return content, filename

    @staticmethod
    async def preview(
        db: AsyncIOMotorDatabase,
        kind: str,
        file: UploadFile,
        user: dict,
    ) -> dict:
        config = get_bulk_config(kind)
        filename = file.filename or f"{kind}.xlsx"

        content = await file.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise BulkFileError("File size exceeds the 2 MB limit.", "FILE_TOO_LARGE")

        parsed = await parse_uploaded_xlsx(content, filename, config)
        validated_rows = await validate_parsed_rows(db, parsed.rows, config)

        total = len(validated_rows)
        valid_count = sum(1 for r in validated_rows if r["status"] == "valid")
        invalid_count = total - valid_count
        summary = {
            "total": total,
            "valid": valid_count,
            "invalid": invalid_count,
            "blankSkipped": parsed.blank_skipped,
        }

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=PREVIEW_TTL_HOURS)
        file_sha256 = hashlib.sha256(content).hexdigest()

        upload_doc = {
            "kind": kind,
            "uploadedBy": user["id"],
            "uploadedByRole": user.get("role"),
            "fileName": filename,
            "fileSha256": file_sha256,
            "sizeBytes": len(content),
            "status": "previewed",
            "counts": summary,
            "rows": validated_rows,
            "createdIds": [],
            "createdAt": now,
            "expiresAt": expires_at,
        }
        res = await db.bulkUploads.insert_one(upload_doc)

        return {
            "uploadId": str(res.inserted_id),
            "fileName": filename,
            "expiresAt": expires_at,
            "summary": summary,
            "rows": validated_rows,
        }

    @staticmethod
    async def confirm(
        db: AsyncIOMotorDatabase,
        kind: str,
        upload_id: str,
        user: dict,
    ) -> dict:
        config = get_bulk_config(kind)
        try:
            oid = ObjectId(upload_id)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bulk upload not found",
                headers={"code": "UPLOAD_NOT_FOUND"},
            )

        # Atomically transition previewed -> processing scoped to uploadedBy
        upload_doc = await db.bulkUploads.find_one_and_update(
            {
                "_id": oid,
                "kind": kind,
                "uploadedBy": user["id"],
                "status": "previewed",
            },
            {"$set": {"status": "processing"}},
            return_document=ReturnDocument.AFTER,
        )
        if not upload_doc:
            existing = await db.bulkUploads.find_one(
                {"_id": oid, "kind": kind, "uploadedBy": user["id"]},
                {"status": 1},
            )
            if not existing:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Bulk upload not found",
                    headers={"code": "UPLOAD_NOT_FOUND"},
                )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This bulk upload has already been processed",
                headers={"code": "BULK_ALREADY_PROCESSED"},
            )

        rows = upload_doc.get("rows") or []
        valid_rows = [r for r in rows if r.get("status") == "valid"]
        if not valid_rows:
            await db.bulkUploads.update_one(
                {"_id": oid},
                {"$set": {"status": "previewed"}},
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="There are no valid rows to import",
                headers={"code": "NO_VALID_ROWS"},
            )

        # Ensure legacy records have claims (at most once) before revalidation
        await backfill_existing_person_identity_claims(db)

        refreshed_rows, changed_to_invalid = await revalidate_staged_rows(db, rows)
        if changed_to_invalid:
            total = len(refreshed_rows)
            valid_count = sum(1 for r in refreshed_rows if r["status"] == "valid")
            refreshed_summary = {
                "total": total,
                "valid": valid_count,
                "invalid": total - valid_count,
                "blankSkipped": (upload_doc.get("counts") or {}).get("blankSkipped", 0),
            }
            await db.bulkUploads.update_one(
                {"_id": oid},
                {
                    "$set": {
                        "status": "previewed",
                        "rows": refreshed_rows,
                        "counts": refreshed_summary,
                    }
                },
            )
            raise BulkRevalidationError(refreshed_summary, refreshed_rows)

        # Pre-generate ObjectIds and build documents using NominationService._build_nominee_doc
        now = datetime.now(timezone.utc)
        upload_id_str = str(oid)
        docs = []
        claim_items = []
        created_ids = []

        for row in valid_rows:
            profile_id = ObjectId()
            profile_id_str = str(profile_id)
            created_ids.append(profile_id_str)
            schema_obj = config.create_schema(
                name=row["name"],
                email=row["email"],
                employeeId=row["employeeId"],
                location=row.get("location"),
                timezone=row.get("timezone"),
            )
            doc = NominationService._build_nominee_doc(
                config.singular,
                schema_obj,
                user,
                cohort_id=None,
                profile_id=profile_id,
                now=now,
            )
            doc["bulkUploadId"] = upload_id_str
            docs.append(doc)
            claim_items.append(
                {
                    "owner_type": config.singular,
                    "owner_id": profile_id_str,
                    "email": doc["email"],
                    "employee_id": doc["employeeId"],
                }
            )

        try:
            await claim_person_identities_bulk(db, claim_items)
        except Exception:
            await db.bulkUploads.update_one({"_id": oid}, {"$set": {"status": "failed"}})
            raise

        try:
            await db[config.collection_name].insert_many(docs, ordered=True)
        except Exception as exc:
            # Compensation: delete any inserted docs and release all claims
            await db[config.collection_name].delete_many({"bulkUploadId": upload_id_str})
            await db.personIdentityClaims.delete_many({"ownerId": {"$in": created_ids}})
            await db.bulkUploads.update_one(
                {"_id": oid},
                {"$set": {"status": "failed", "failureReason": str(exc)}},
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Bulk import failed and was rolled back",
                headers={"code": "BULK_IMPORT_FAILED"},
            )

        confirmed_at = datetime.now(timezone.utc)
        await db.bulkUploads.update_one(
            {"_id": oid},
            {
                "$set": {
                    "status": "confirmed",
                    "createdIds": created_ids,
                    "confirmedAt": confirmed_at,
                },
                "$unset": {"expiresAt": ""},
            },
        )

        skipped_count = len(rows) - len(valid_rows)
        return {
            "imported": len(created_ids),
            "skipped": skipped_count,
            "uploadId": upload_id_str,
        }

    @staticmethod
    async def generate_error_report(
        db: AsyncIOMotorDatabase,
        kind: str,
        upload_id: str,
        user: dict,
    ) -> Tuple[bytes, str]:
        config = get_bulk_config(kind)
        try:
            oid = ObjectId(upload_id)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bulk upload not found",
                headers={"code": "UPLOAD_NOT_FOUND"},
            )

        upload_doc = await db.bulkUploads.find_one(
            {"_id": oid, "kind": kind, "uploadedBy": user["id"]},
            {"rows": 1, "fileName": 1},
        )
        if not upload_doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bulk upload not found",
                headers={"code": "UPLOAD_NOT_FOUND"},
            )

        content = build_error_report_bytes(config, upload_doc.get("rows") or [])
        filename = f"{kind}-bulk-upload-errors-{upload_id}.xlsx"
        return content, filename
