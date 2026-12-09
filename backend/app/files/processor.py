"""Safe file validation, streaming size enforcement, extraction, and storage abstraction."""

from __future__ import annotations

import hashlib
import io
import os
import re
import tempfile
import uuid
import zipfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Optional, Tuple

from docx import Document as DocxDocument
from fastapi import UploadFile as FastAPIUploadFile
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import NotFoundError, PayloadTooLargeError, ValidationAppError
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
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB zip-bomb ceiling
MAX_DOCX_ENTRIES = 2000
MAX_IMAGE_PIXELS = 25_000_000  # 25 MP decompression bomb ceiling
MAX_IMAGE_DIMENSION = 8192
STREAM_CHUNK_SIZE = 64 * 1024

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class FileStorageBackend(ABC):
    """Storage abstraction enabling local disk or future object storage backends."""

    @abstractmethod
    def save_atomic(self, user_id: str, disk_name: str, data: bytes) -> str:
        """Persist bytes atomically and return an opaque storage key/path."""

    @abstractmethod
    def read_bytes(self, stored_ref: str) -> bytes:
        """Read stored bytes safely."""

    @abstractmethod
    def delete(self, stored_ref: str) -> None:
        """Delete stored object if it exists."""


class LocalFileStorage(FileStorageBackend):
    """Atomic, traversal-safe local filesystem storage backend."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir.resolve()

    def _safe_user_dir(self, user_id: str) -> Path:
        safe_uid = re.sub(r"[^A-Za-z0-9_-]", "", user_id)
        if not safe_uid:
            raise ValidationAppError("Invalid user storage scope.")
        target_dir = (self.base_dir / safe_uid).resolve()
        if not str(target_dir).startswith(str(self.base_dir)):
            raise ValidationAppError("Invalid storage path.")
        target_dir.mkdir(parents=True, exist_ok=True)
        return target_dir

    def save_atomic(self, user_id: str, disk_name: str, data: bytes) -> str:
        user_dir = self._safe_user_dir(user_id)
        target_path = (user_dir / os.path.basename(disk_name)).resolve()
        if not str(target_path).startswith(str(user_dir)):
            raise ValidationAppError("Invalid target filename.")
        fd, tmp_name = tempfile.mkstemp(prefix=".upload_", dir=str(user_dir))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return str(target_path)

    def read_bytes(self, stored_ref: str) -> bytes:
        p = Path(stored_ref).resolve()
        if not str(p).startswith(str(self.base_dir)) or not p.is_file():
            raise NotFoundError("Stored file content is unavailable.")
        return p.read_bytes()

    def delete(self, stored_ref: str) -> None:
        try:
            p = Path(stored_ref).resolve()
            if str(p).startswith(str(self.base_dir)):
                p.unlink(missing_ok=True)
        except OSError:
            pass


def get_storage_backend(settings: Settings) -> FileStorageBackend:
    return LocalFileStorage(settings.upload_path)


def _sanitize_filename(filename: str) -> str:
    base = os.path.basename(filename or "upload.txt")
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    return cleaned[:160] or "upload.txt"


async def read_upload_bounded(upload: FastAPIUploadFile, max_bytes: int) -> bytes:
    """Stream-read an uploaded file in chunks and abort immediately if it exceeds max_bytes."""
    chunks: List[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(STREAM_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            chunks.clear()
            max_mb = max(1, max_bytes // (1024 * 1024))
            raise PayloadTooLargeError(f"File exceeds maximum allowed size of {max_mb} MB.")
        chunks.append(chunk)
    return b"".join(chunks)


def _validate_declared_mime(file_kind: str, ext: str, declared_mime: Optional[str]) -> None:
    if not declared_mime:
        return
    dm = declared_mime.split(";")[0].strip().lower()
    if dm in {"", "application/octet-stream"}:
        return
    if file_kind == "pdf" and dm != "application/pdf":
        raise ValidationAppError("Declared MIME type does not match PDF file extension.")
    if file_kind == "docx" and dm not in {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
    }:
        raise ValidationAppError("Declared MIME type does not match DOCX file extension.")
    if file_kind == "image" and not dm.startswith("image/"):
        raise ValidationAppError("Declared MIME type does not match image file extension.")
    if file_kind == "txt" and not (dm.startswith("text/") or dm in {"application/json", "application/csv"}):
        raise ValidationAppError(f"Declared MIME type '{dm}' is invalid for '{ext}' file.")


def _extract_txt(data: bytes) -> str:
    if b"\x00" in data[:8192]:
        raise ValidationAppError("Binary content is not allowed in text uploads.")
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            text = data.decode(enc)
            return text[:MAX_EXTRACTED_CHARS]
        except UnicodeDecodeError:
            continue
    raise ValidationAppError("Text file encoding is not supported.")


def _extract_pdf(data: bytes) -> str:
    if not data.lstrip()[:8].startswith(b"%PDF-"):
        raise ValidationAppError("Invalid PDF signature.")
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
    if not data.startswith(b"PK\x03\x04") and not data.startswith(b"PK\x05\x06"):
        raise ValidationAppError("Invalid DOCX archive signature.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_DOCX_ENTRIES:
                raise ValidationAppError("DOCX archive contains too many entries.")
            total_uncompressed = sum(info.file_size for info in infos)
            if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise ValidationAppError("DOCX uncompressed content exceeds safety limits.")
            if not any(info.filename == "word/document.xml" for info in infos):
                raise ValidationAppError("Archive is not a valid DOCX document.")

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


def _validate_image(data: bytes, expected_ext: str) -> Tuple[int, int, str]:
    sig_ok = (
        (expected_ext == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n"))
        or (expected_ext in {".jpg", ".jpeg"} and data.startswith(b"\xff\xd8\xff"))
        or (expected_ext == ".webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )
    if not sig_ok:
        raise ValidationAppError("Image file content does not match its declared extension.")
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
        with Image.open(io.BytesIO(data)) as img2:
            width, height = img2.size
            fmt = (img2.format or "").lower()
            if fmt not in {"png", "jpeg", "jpg", "webp"}:
                raise ValidationAppError("Unsupported decoded image format.")
            if width <= 0 or height <= 0 or width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
                raise ValidationAppError("Image dimensions are out of allowed bounds.")
            if width * height > MAX_IMAGE_PIXELS:
                raise ValidationAppError("Image pixel count exceeds safety limit.")
            return width, height, f"image/{'jpeg' if fmt == 'jpg' else fmt}"
    except ValidationAppError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, Exception) as exc:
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
        model_id: Optional[str] = None,
        declared_mime_type: Optional[str] = None,
    ) -> UploadedFile:
        if not raw_bytes:
            raise ValidationAppError("Uploaded file is empty.")
        if len(raw_bytes) > settings.MAX_UPLOAD_BYTES:
            max_mb = max(1, settings.MAX_UPLOAD_BYTES // (1024 * 1024))
            raise PayloadTooLargeError(f"File exceeds maximum allowed size of {max_mb} MB.")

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
        _validate_declared_mime(file_kind, ext, declared_mime_type)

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
            active_model = model_id or settings.NEMOTRON_MODEL
            if not supports_images:
                raise ValidationAppError(
                    f"Image upload rejected: the active model ({active_model}) is text-only and does not support image inputs."
                )
            img_w, img_h, verified_mime = _validate_image(raw_bytes, ext)
            mime_type = verified_mime

        storage = get_storage_backend(settings)
        disk_name = f"{uuid.uuid4().hex}_{safe_name}"
        stored_path = storage.save_atomic(user_id, disk_name, raw_bytes)

        record = UploadedFile(
            user_id=user_id,
            conversation_id=conversation_id,
            original_filename=safe_name,
            stored_path=stored_path,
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
        try:
            db.add(record)
            db.commit()
            db.refresh(record)
            return record
        except Exception:
            db.rollback()
            storage.delete(stored_path)
            raise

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
    def delete_file(db: Session, settings: Settings, user_id: str, file_id: str) -> None:
        rec = FileService.get_file(db, user_id, file_id)
        get_storage_backend(settings).delete(rec.stored_path)
        db.delete(rec)
        db.commit()

    @staticmethod
    def cleanup_conversation_files(db: Session, settings: Settings, user_id: str, conversation_id: str) -> None:
        files = db.scalars(
            select(UploadedFile).where(
                UploadedFile.user_id == user_id,
                UploadedFile.conversation_id == conversation_id,
            )
        ).all()
        storage = get_storage_backend(settings)
        for f in files:
            storage.delete(f.stored_path)
