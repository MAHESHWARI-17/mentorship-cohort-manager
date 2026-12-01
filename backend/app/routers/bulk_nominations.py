"""Bulk nomination upload routes for trainees and mentors."""
from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import JSONResponse, Response
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.core.db import get_database
from app.services.bulk_upload.config import BULK_UPLOAD_ROLES, get_bulk_config
from app.services.bulk_upload.parser import BulkFileError
from app.services.bulk_upload.service import BulkRevalidationError, BulkUploadService

router = APIRouter(prefix="/nominations/bulk/{kind}", tags=["Bulk Nominations"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class BulkConfirmRequest(BaseModel):
    uploadId: str


@router.get("/template")
async def download_bulk_template(
    kind: str,
    current_user: dict = Depends(BULK_UPLOAD_ROLES),
):
    content, filename = BulkUploadService.build_template(kind)
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/preview")
async def preview_bulk_upload(
    kind: str,
    file: UploadFile = File(...),
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(BULK_UPLOAD_ROLES),
):
    get_bulk_config(kind)
    try:
        return await BulkUploadService.preview(db, kind, file, current_user)
    except BulkFileError as exc:
        body = {"detail": exc.detail, "code": exc.code}
        if exc.errors is not None:
            body["errors"] = exc.errors
        return JSONResponse(status_code=exc.status_code, content=body)


@router.post("/confirm")
async def confirm_bulk_upload(
    kind: str,
    payload: BulkConfirmRequest,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(BULK_UPLOAD_ROLES),
):
    get_bulk_config(kind)
    try:
        return await BulkUploadService.confirm(db, kind, payload.uploadId, current_user)
    except BulkRevalidationError as exc:
        return JSONResponse(
            status_code=409,
            content={
                "detail": str(exc),
                "code": "BULK_REVALIDATION_FAILED",
                "summary": exc.summary,
                "rows": exc.rows,
            },
        )


@router.get("/uploads/{upload_id}/error-report")
async def download_bulk_error_report(
    kind: str,
    upload_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: dict = Depends(BULK_UPLOAD_ROLES),
):
    get_bulk_config(kind)
    content, filename = await BulkUploadService.generate_error_report(db, kind, upload_id, current_user)
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
