"""Safe file validation, document text extraction, and user-isolated file storage."""

from __future__ import annotations

import hashlib
import io
import os
import re
import uuid
from pathlib import Path
from typing import List, Optional, Tuple

from docx import Document as DocxDocument
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import NotFoundError, ValidationAppError
from app.models.models import Conversation, UploadedFile

ALLOWED_EXTENSIONS = {
    ".txt": ("txt", "text/plain"),
    ".md": ("txt", "text/markdown"),
    ".csv": ("txt", "text/csv"),
    ".json": ("txt", "application/json"),
    ".pdf": ("pdf", "application/pdf"),
    ".docx": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".png": ("image", "image/png"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".webp": ("image", "image/webp"),
}

MAX_EXTRACTED_CHARS = 60_000


def _sanitize_filename(filename: str) -> str:
    base = os.path.basename(filename or "upload.txt")
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    return cleaned[:160] or "upload.txt"


def _extract_txt(data: bytes) -> str:
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            text = data.decode(enc)
            return text[:MAX_EXTRACTED_CHARS]
        except UnicodeDecodeError:
            continue
    raise ValidationAppError("Text file encoding is not supported.")


def _extract_pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        pages: List[str] = []
        for idx, page in enumerate(reader.pages[:60]):
            txt = page.extract_text() or ""
            if txt.strip():
                pages.append(f"[Page {idx + 1}]\n{txt.strip()}")
        combined = "\n\n".join(pages).strip()
        if not combined:
            raise ValidationAppError("No selectable text could be extracted from this PDF.")
        return combined[:MAX_EXTRACTED_CHARS]
    except ValidationAppError:
        raise
    except Exception as exc:
        raise ValidationAppError(f"Invalid or unreadable PDF file: {exc}") from exc


def _extract_docx(data: bytes) -> str:
    try:
        doc = DocxDocument(io.BytesIO(data))
        parts: List[str] = []
        for p in doc.paragraphs:
            if p.text.strip():
                parts.append(p.text.strip())
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        combined = "\n".join(parts).strip()
        if not combined:
            raise ValidationAppError("DOCX document appears to contain no readable text.")
        return combined[:MAX_EXTRACTED_CHARS]
    except ValidationAppError:
        raise
    except Exception as exc:
        raise ValidationAppError(f"Invalid or unreadable DOCX file: {exc}") from exc


def _validate_image(data: bytes) -> Tuple[int, int, str]:
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
        with Image.open(io.BytesIO(data)) as img2:
            width, height = img2.size
            fmt = (img2.format or "PNG").lower()
            if width <= 0 or height <= 0 or width > 12000 or height > 12000:
                raise ValidationAppError("Image dimensions are out of allowed bounds.")
            return width, height, f"image/{'jpeg' if fmt == 'jpg' else fmt}"
    except ValidationAppError:
        raise
    except (UnidentifiedImageError, Exception) as exc:
        raise ValidationAppError(f"Invalid or corrupted image file: {exc}") from exc


class FileService:
    """Validates, extracts, stores, and cleans up user-owned uploaded files."""

    @staticmethod
    def process_and_store(
        db: Session,
        settings: Settings,
        *,
        user_id: str,
        filename: str,
        raw_bytes: bytes,
        conversation_id: Optional[str] = None,
        supports_images: bool = False,
    ) -> UploadedFile:
        if not raw_bytes:
            raise ValidationAppError("Uploaded file is empty.")
        if len(raw_bytes) > settings.MAX_UPLOAD_BYTES:
            max_mb = settings.MAX_UPLOAD_BYTES // (1024 * 1024)
            raise ValidationAppError(f"File exceeds maximum allowed size of {max_mb} MB.")

        if conversation_id:
            conv = db.scalar(
                select(Conversation).where(
                    Conversation.id == conversation_id,
                    Conversation.user_id == user_id,
                )
            )
            if conv is None:
                raise NotFoundError("Conversation not found.")

        safe_name = _sanitize_filename(filename)
        ext = Path(safe_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            supported = ", ".join(sorted(ALLOWED_EXTENSIONS.keys()))
            raise ValidationAppError(f"Unsupported file type '{ext}'. Allowed: {supported}")

        file_kind, mime_type = ALLOWED_EXTENSIONS[ext]
        extracted_text: Optional[str] = None
        extraction_status = "ready"
        error_message: Optional[str] = None
        img_w: Optional[int] = None
        img_h: Optional[int] = None

        if file_kind == "txt":
            extracted_text = _extract_txt(raw_bytes)
        elif file_kind == "pdf":
            extracted_text = _extract_pdf(raw_bytes)
        elif file_kind == "docx":
            extracted_text = _extract_docx(raw_bytes)
        elif file_kind == "image":
            img_w, img_h, verified_mime = _validate_image(raw_bytes)
            mime_type = verified_mime
            if not supports_images:
                extraction_status = "unsupported_vision"
                error_message = (
                    f"Image validated ({img_w}x{img_h}), but the active model "
                    f"({settings.NEMOTRON_MODEL}) does not support multimodal image inputs."
                )

        user_dir = settings.upload_path / user_id
        user_dir.mkdir(parents=True, exist_ok=True)
        disk_name = f"{uuid.uuid4().hex}_{safe_name}"
        target_path = user_dir / disk_name
        target_path.write_bytes(raw_bytes)

        record = UploadedFile(
            user_id=user_id,
            conversation_id=conversation_id,
            original_filename=safe_name,
            stored_path=str(target_path),
            mime_type=mime_type,
            file_kind=file_kind,
            size_bytes=len(raw_bytes),
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
            extraction_status=extraction_status,
            extracted_text=extracted_text,
            error_message=error_message,
            image_width=img_w,
            image_height=img_h,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    @staticmethod
    def list_files(
        db: Session,
        user_id: str,
        *,
        conversation_id: Optional[str] = None,
    ) -> List[UploadedFile]:
        stmt = select(UploadedFile).where(UploadedFile.user_id == user_id)
        if conversation_id:
            stmt = stmt.where(UploadedFile.conversation_id == conversation_id)
        return list(db.scalars(stmt.order_by(UploadedFile.created_at.desc())).all())

    @staticmethod
    def get_files_by_ids(
        db: Session,
        user_id: str,
        file_ids: List[str],
    ) -> List[UploadedFile]:
        if not file_ids:
            return []
        files = list(
            db.scalars(
                select(UploadedFile).where(
                    UploadedFile.user_id == user_id,
                    UploadedFile.id.in_(file_ids),
                )
            ).all()
        )
        if len(files) != len(set(file_ids)):
            raise NotFoundError("One or more requested files were not found.")
        return files

    @staticmethod
    def get_file(db: Session, user_id: str, file_id: str) -> UploadedFile:
        rec = db.scalar(
            select(UploadedFile).where(UploadedFile.id == file_id, UploadedFile.user_id == user_id)
        )
        if rec is None:
            raise NotFoundError("Uploaded file not found.")
        return rec

    @staticmethod
    def delete_file(db: Session, user_id: str, file_id: str) -> None:
        rec = FileService.get_file(db, user_id, file_id)
        try:
            Path(rec.stored_path).unlink(missing_ok=True)
        except OSError:
            pass
        db.delete(rec)
        db.commit()

    @staticmethod
    def cleanup_conversation_files(db: Session, user_id: str, conversation_id: str) -> None:
        files = db.scalars(
            select(UploadedFile).where(
                UploadedFile.user_id == user_id,
                UploadedFile.conversation_id == conversation_id,
            )
        ).all()
        for f in files:
            try:
                Path(f.stored_path).unlink(missing_ok=True)
            except OSError:
                pass
