from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from ..access import require_course_access
from ..cloud_storage import restore_upload, discard_upload
from ..dependencies import CurrentUser, DB, require_roles
from ..document_ingestion import chunk_text, classify_chunk, extract_document_with_vision, store_upload
from ..knowledge_gateway import index_course_chunks, knowledge_service_url
from ..models import AuditLog, ContentChunk, ContentDocument, CourseConcept, Role, User, StudyResourceVisit, utcnow


router = APIRouter(prefix="/api/courses", tags=["course-materials"])
ALLOWED_EXTENSIONS = {".pdf", ".pptx", ".docx", ".txt"}


def document_out(document: ContentDocument) -> dict:
    return {"id": document.id, "name": document.original_name, "storage_key": document.storage_key, "mime_type": document.mime_type, "size_bytes": document.size_bytes, "checksum_sha256": document.checksum_sha256, "status": document.status, "embedding_status": document.embedding_status, "chunk_count": document.chunk_count, "created_at": document.created_at,
            "visual_status": document.visual_status, "visual_detail": document.visual_detail,
            "extracted_characters": document.extracted_characters, "image_count": document.image_count}


@router.get("/{course_id}/materials")
def list_materials(course_id: int, user: CurrentUser, db: DB):
    require_course_access(course_id, user, db)
    query = select(ContentDocument).where(ContentDocument.course_id == course_id, ContentDocument.is_visible.is_(True)).order_by(ContentDocument.created_at.desc())
    return [document_out(document) for document in db.scalars(query)]


@router.post("/{course_id}/materials", status_code=201)
async def upload_material(course_id: int, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER)), file: UploadFile = File(...)):
    require_course_access(course_id, actor, db, manage=True)
    stored = None
    visual = None
    committed = False
    try:
        stored = await store_upload(file, allowed_extensions=ALLOWED_EXTENSIONS, unsupported_detail="Supported files: PDF, PPTX, DOCX, and TXT")
        document = ContentDocument(course_id=course_id, uploaded_by_id=actor.id, original_name=stored.original_name, storage_key=stored.storage_key, mime_type=file.content_type, size_bytes=stored.size_bytes, checksum_sha256=stored.checksum_sha256, status="queued")
        db.add(document)
        db.flush()
        try:
            text, _sections, _images, visual = await run_in_threadpool(extract_document_with_vision, stored.target, stored.extension)
            document.extracted_characters, document.image_count = len(text), _images
            document.visual_status, document.visual_detail = visual.status, visual.detail
            chunks = chunk_text(text)
            topics = set()
            created_chunks = []
            for ordinal, value in enumerate(chunks):
                topic, bloom = classify_chunk(value)
                topics.add(topic)
                chunk = ContentChunk(document_id=document.id, course_id=course_id, ordinal=ordinal, text=value, char_count=len(value), topic_label=topic, bloom_level=bloom)
                db.add(chunk)
                created_chunks.append(chunk)
            existing_topics = set(db.scalars(select(CourseConcept.name).where(CourseConcept.course_id == course_id, CourseConcept.name.in_(topics)))) if topics else set()
            db.add_all(CourseConcept(course_id=course_id, name=topic) for topic in sorted(topics - existing_topics))
            document.status = "ready" if chunks else "failed"
            document.embedding_status = "pending" if chunks else "not_applicable"
            document.chunk_count = len(chunks)
        except ValueError:
            # Preserve the original upload for download, but never expose corrupt
            # content to retrieval or a future AI service.
            document.status = "failed"
            document.chunk_count = 0
        db.add(AuditLog(actor_id=actor.id, action="material.upload", target_type="content_document", target_id=str(document.id), details={"course_id": course_id, "name": stored.original_name, "size_bytes": stored.size_bytes}))
        db.commit()
        committed = True
        db.refresh(document)
        if document.status == "ready":
            embedded = await index_course_chunks(course_id, [
                {"id": chunk.id, "document_id": document.id, "document_name": document.original_name, "text": chunk.text, "topic": chunk.topic_label, "bloom": chunk.bloom_level}
                for chunk in created_chunks
            ])
            document.embedding_status = "ready" if embedded else "degraded" if knowledge_service_url() else "lexical_only"
            db.commit()
        return {**document_out(document), "visual_status": visual.status if visual else "failed", "visual_detail": visual.detail if visual else ""}
    except Exception:
        if stored and not committed:
            db.rollback()
            await run_in_threadpool(discard_upload, stored.storage_key)
        raise
    finally:
        await file.close()


@router.get("/{course_id}/materials/{document_id}/download")
def download_material(course_id: int, document_id: int, user: CurrentUser, db: DB):
    require_course_access(course_id, user, db)
    document = db.scalar(select(ContentDocument).where(ContentDocument.id == document_id, ContentDocument.course_id == course_id, ContentDocument.is_visible.is_(True)))
    if not document or not document.storage_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Material not found")
    from ..deployment_role import is_light
    from ..cloud_storage import cloud_storage_enabled, signed_download_url
    if is_light() and cloud_storage_enabled():
        url = signed_download_url(document.storage_key, document.original_name)
        _visit(document_id, user, db)
        return JSONResponse({"url": url, "filename": document.original_name})
    target = restore_upload(document.storage_key, document.checksum_sha256)
    _visit(document_id, user, db)
    return FileResponse(target, media_type=document.mime_type or "application/octet-stream", filename=document.original_name)


def _visit(document_id, user, db):
    visit = db.get(StudyResourceVisit, (user.id, document_id)) or StudyResourceVisit(user_id=user.id, document_id=document_id)
    visit.visited_at = utcnow()
    db.add(visit)
    db.commit()


@router.post("/{course_id}/materials/{document_id}/visit")
def visit_material(course_id: int, document_id: int, user: CurrentUser, db: DB):
    require_course_access(course_id, user, db)
    document = db.scalar(select(ContentDocument).where(ContentDocument.id == document_id,
        ContentDocument.course_id == course_id, ContentDocument.is_visible.is_(True)))
    if not document:
        raise HTTPException(404, "Material not found")
    _visit(document_id, user, db)
    return {"visited": True}


@router.delete("/{course_id}/materials/{document_id}", status_code=204)
def delete_material(course_id: int, document_id: int, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    require_course_access(course_id, actor, db, manage=True)
    document = db.scalar(select(ContentDocument).where(ContentDocument.id == document_id, ContentDocument.course_id == course_id))
    if not document:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Material not found")
    document.is_visible = False
    db.add(AuditLog(actor_id=actor.id, action="material.archive", target_type="content_document", target_id=str(document.id), details={"course_id": course_id}))
    db.commit()
