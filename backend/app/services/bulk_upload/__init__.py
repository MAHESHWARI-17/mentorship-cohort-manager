"""Bulk upload service package for trainees and mentors."""
from app.services.bulk_upload.config import BULK_UPLOAD_ROLES, BulkKindConfig, get_bulk_config
from app.services.bulk_upload.service import BulkUploadService

__all__ = [
    "BULK_UPLOAD_ROLES",
    "BulkKindConfig",
    "get_bulk_config",
    "BulkUploadService",
]
