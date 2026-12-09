"""Document and image upload, extraction metadata, and deletion routes."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile as FastAPIUploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import (
    acquire_bounded_slot,
    enforce_upload_rate_limit,
    get_app_settings,
    get_current_user,
    get_db,
    get_metrics,
    get_provider,
)
from app.core.config import Settings
from app.core.exceptions import PayloadTooLargeError
from app.files.processor import FileService, read_upload_bounded
from app.llm.provider import LLMProvider
from app.models.models import UploadedFile, User
from app.schemas import UploadedFileResponse

router = APIRouter(prefix="/api/files", tags=["files"])


def _to_response(rec: UploadedFile) -> UploadedFileResponse:
    preview = rec.extracted_text[:400] if rec.extracted_text else None
    return UploadedFileResponse(
        id=rec.id,
        conversation_id=rec.conversation_id,
        original_filename=rec.original_filename,
        mime_type=rec.mime_type,
        file_kind=rec.file_kind,
        size_bytes=rec.size_bytes,
        extraction_status=rec.extraction_status,
        extracted_preview=preview,
        error_message=rec.error_message,
        image_width=rec.image_width,
        image_height=rec.image_height,
        created_at=rec.created_at,
    )


@router.post(
    "/upload",
    response_model=UploadedFileResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_upload_rate_limit)],
)
async def upload_file(
    request: Request,
    file: FastAPIUploadFile = File(...),
    conversation_id: Optional[str] = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    provider: LLMProvider = Depends(get_provider),
) -> UploadedFileResponse:
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > settings.MAX_UPLOAD_BYTES + 16_384:
                max_mb = max(1, settings.MAX_UPLOAD_BYTES // (1024 * 1024))
                raise PayloadTooLargeError(f"File exceeds maximum allowed size of {max_mb} MB.")
        except ValueError:
            pass

    upload_sem = getattr(request.app.state, "upload_semaphore", None)
    metrics = get_metrics(request)
    async with acquire_bounded_slot(
        upload_sem,
        busy_message="Upload capacity is busy. Please retry shortly.",
        metrics=metrics,
        metric_name="upload",
    ):
        try:
            raw = await read_upload_bounded(file, settings.MAX_UPLOAD_BYTES)
        finally:
            await file.close()

        caps = provider.capabilities
        rec = FileService.process_and_store(
            db,
            settings,
            user_id=current_user.id,
            filename=file.filename or "upload.txt",
            raw_bytes=raw,
            conversation_id=conversation_id,
            supports_images=caps.supports_images and caps.vision_verified,
            model_id=caps.model_id,
            declared_mime_type=file.content_type,
        )
        return _to_response(rec)


@router.get("", response_model=List[UploadedFileResponse])
def list_files(
    conversation_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[UploadedFileResponse]:
    items = FileService.list_files(db, current_user.id, conversation_id=conversation_id)
    return [_to_response(f) for f in items]


@router.get("/{file_id}", response_model=UploadedFileResponse)
def get_file_metadata(
    file_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UploadedFileResponse:
    rec = FileService.get_file(db, current_user.id, file_id)
    return _to_response(rec)


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_file(
    file_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> None:
    FileService.delete_file(db, settings, current_user.id, file_id)
