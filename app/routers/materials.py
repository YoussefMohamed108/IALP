from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from ..access import require_course_access
from ..config import settings
from ..dependencies import CurrentUser, DB, require_roles
from ..document_ingestion import chunk_text, extract_document
from ..models import AuditLog, ContentChunk, ContentDocument, Role, User


router = APIRouter(prefix="/api/courses", tags=["course-materials"])
ALLOWED_EXTENSIONS = {".pdf", ".pptx", ".docx", ".txt"}


def document_out(document: ContentDocument) -> dict:
    return {"id": document.id, "name": document.original_name, "storage_key": document.storage_key, "mime_type": document.mime_type, "size_bytes": document.size_bytes, "checksum_sha256": document.checksum_sha256, "status": document.status, "chunk_count": document.chunk_count, "created_at": document.created_at}


@router.get("/{course_id}/materials")
def list_materials(course_id: int, user: CurrentUser, db: DB):
    require_course_access(course_id, user, db)
    query = select(ContentDocument).where(ContentDocument.course_id == course_id, ContentDocument.is_visible.is_(True)).order_by(ContentDocument.created_at.desc())
    return [document_out(document) for document in db.scalars(query)]


@router.post("/{course_id}/materials", status_code=201)
async def upload_material(course_id: int, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER)), file: UploadFile = File(...)):
    require_course_access(course_id, actor, db, manage=True)
    original_name = "".join(character for character in Path(file.filename or "upload").name if character.isprintable() and character not in "\r\n")[:255] or "upload"
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Supported files: PDF, PPTX, DOCX, and TXT")
    storage_key = f"{uuid.uuid4().hex}{extension}"
    target = settings.storage_dir / storage_key
    temporary = target.with_suffix(target.suffix + ".part")
    digest = hashlib.sha256()
    size = 0
    try:
        with temporary.open("xb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_mb * 1024 * 1024:
                    raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Maximum upload size is {settings.max_upload_mb} MB")
                digest.update(chunk)
                output.write(chunk)
        temporary.replace(target)
        document = ContentDocument(course_id=course_id, uploaded_by_id=actor.id, original_name=original_name, storage_key=storage_key, mime_type=file.content_type, size_bytes=size, checksum_sha256=digest.hexdigest(), status="queued")
        db.add(document)
        db.flush()
        try:
            text, _sections, _images = extract_document(target, extension)
            chunks = chunk_text(text)
            for ordinal, value in enumerate(chunks):
                db.add(ContentChunk(document_id=document.id, course_id=course_id, ordinal=ordinal, text=value, char_count=len(value)))
            document.status = "ready" if chunks else "failed"
            document.chunk_count = len(chunks)
        except ValueError:
            # Preserve the original upload for download, but never expose corrupt
            # content to retrieval or a future AI service.
            document.status = "failed"
            document.chunk_count = 0
        db.add(AuditLog(actor_id=actor.id, action="material.upload", target_type="content_document", target_id=str(document.id), details={"course_id": course_id, "name": original_name, "size_bytes": size}))
        db.commit()
        db.refresh(document)
        return document_out(document)
    except Exception:
        temporary.unlink(missing_ok=True)
        if "target" in locals() and target.exists() and not db.scalar(select(ContentDocument.id).where(ContentDocument.storage_key == storage_key)):
            target.unlink(missing_ok=True)
        raise
    finally:
        await file.close()


@router.get("/{course_id}/materials/{document_id}/download")
def download_material(course_id: int, document_id: int, user: CurrentUser, db: DB):
    require_course_access(course_id, user, db)
    document = db.scalar(select(ContentDocument).where(ContentDocument.id == document_id, ContentDocument.course_id == course_id, ContentDocument.is_visible.is_(True)))
    if not document or not document.storage_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Material not found")
    target = settings.storage_dir / document.storage_key
    if not target.is_file():
        raise HTTPException(status.HTTP_410_GONE, "Stored material is unavailable")
    return FileResponse(target, media_type=document.mime_type or "application/octet-stream", filename=document.original_name)


@router.delete("/{course_id}/materials/{document_id}", status_code=204)
def delete_material(course_id: int, document_id: int, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    require_course_access(course_id, actor, db, manage=True)
    document = db.scalar(select(ContentDocument).where(ContentDocument.id == document_id, ContentDocument.course_id == course_id))
    if not document:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Material not found")
    document.is_visible = False
    db.add(AuditLog(actor_id=actor.id, action="material.archive", target_type="content_document", target_id=str(document.id), details={"course_id": course_id}))
    db.commit()
