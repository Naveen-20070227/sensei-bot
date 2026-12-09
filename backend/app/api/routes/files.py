"""Document and image upload, extraction metadata, and deletion routes."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile as FastAPIUploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_current_user, get_db, get_provider
from app.core.config import Settings
from app.files.processor import FileService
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


@router.post("/upload", response_model=UploadedFileResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: FastAPIUploadFile = File(...),
    conversation_id: Optional[str] = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    provider: LLMProvider = Depends(get_provider),
) -> UploadedFileResponse:
    raw = await file.read()
    rec = FileService.process_and_store(
        db,
        settings,
        user_id=current_user.id,
        filename=file.filename or "upload.txt",
        raw_bytes=raw,
        conversation_id=conversation_id,
        supports_images=provider.capabilities.supports_images,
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
) -> None:
    FileService.delete_file(db, current_user.id, file_id)
