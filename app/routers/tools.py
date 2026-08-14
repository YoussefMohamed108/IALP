from __future__ import annotations

import json

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status

from ..access import require_course_access
from ..config import settings
from ..dependencies import CurrentUser, DB
from ..document_ingestion import IngestedDocument, ingest_upload, remove_ingested_files
from ..model_gateway import TOOL_MAP, TOOLS, run_tool
from ..models import AIJob, AIJobAttachment, AuditLog, Role, StudentProfile
from ..rate_limit import reject_if_limited
from ..schemas import ToolRunRequest


router = APIRouter(prefix="/api/tools", tags=["ai-tools"])


@router.get("")
def list_tools(user: CurrentUser):
    return [{"slug": tool.slug, "name": tool.name, "description": tool.description, "icon": tool.icon, "attachment_types": ["pdf", "pptx", "docx"]} for tool in TOOLS if user.role in tool.roles]


def validate_tool_access(slug: str, user: CurrentUser, db: DB, course_id: int | None = None):
    tool = TOOL_MAP.get(slug)
    if not tool:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "AI module not found")
    if user.role not in tool.roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This tool is not available for your role")
    if course_id is not None:
        require_course_access(course_id, user, db)
    if slug == "engagement-detector" and user.role == Role.STUDENT:
        profile = db.get(StudentProfile, user.id)
        if not profile or not profile.webcam_consent:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Enable explicit engagement consent before using this tool")
    return tool


@router.post("/{slug}/run")
async def execute_tool(slug: str, payload: ToolRunRequest, user: CurrentUser, db: DB):
    reject_if_limited(f"ai:{user.id}", limit=30, window_seconds=60)
    validate_tool_access(slug, user, db, payload.course_id)
    result, latency, source = await run_tool(slug, payload.input)
    job = AIJob(module=slug, requested_by_id=user.id, course_id=payload.course_id, input_data=payload.input, output_data=result, latency_ms=latency)
    db.add(job)
    db.commit()
    return {"job_id": job.id, "module": slug, "source": source, "latency_ms": latency, "result": result}


@router.post("/{slug}/run-with-attachments")
async def execute_tool_with_attachments(
    slug: str,
    user: CurrentUser,
    db: DB,
    course_id: int = Form(...),
    input: str = Form("{}"),
    files: list[UploadFile] = File(...),
):
    reject_if_limited(f"ai:{user.id}", limit=30, window_seconds=60)
    validate_tool_access(slug, user, db, course_id)
    if not files:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose at least one attachment")
    if len(files) > settings.max_tool_attachments:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"A maximum of {settings.max_tool_attachments} attachments is allowed per run")
    try:
        payload = json.loads(input)
    except json.JSONDecodeError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Tool input must be valid JSON") from error
    if not isinstance(payload, dict):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Tool input must be a JSON object")

    documents: list[IngestedDocument] = []
    try:
        for file in files:
            documents.append(await ingest_upload(file))
        model_payload = {**payload, "course_id": course_id, "documents": [document.model_context() for document in documents]}
        result, latency, source = await run_tool(slug, model_payload)
        stored_input = {**payload, "attachments": [{"name": document.original_name, "checksum_sha256": document.checksum_sha256, "extracted_characters": len(document.text)} for document in documents]}
        job = AIJob(module=slug, requested_by_id=user.id, course_id=course_id, input_data=stored_input, output_data=result, latency_ms=latency)
        db.add(job)
        db.flush()
        for document in documents:
            db.add(AIJobAttachment(job_id=job.id, original_name=document.original_name, storage_key=document.storage_key, mime_type=document.mime_type, size_bytes=document.size_bytes, checksum_sha256=document.checksum_sha256, extracted_characters=len(document.text), section_count=document.section_count, image_count=document.image_count))
        db.add(AuditLog(actor_id=user.id, action="ai_tool.run_with_attachments", target_type="ai_job", target_id=str(job.id), details={"module": slug, "course_id": course_id, "attachment_count": len(documents)}))
        db.commit()
        return {
            "job_id": job.id,
            "module": slug,
            "source": source,
            "latency_ms": latency,
            "result": result,
            "attachments": [{"name": document.original_name, "mime_type": document.mime_type, "size_bytes": document.size_bytes, "characters": len(document.text), "sections": document.section_count, "images": document.image_count, "status": "extracted"} for document in documents],
        }
    except Exception:
        db.rollback()
        remove_ingested_files(documents)
        raise
    finally:
        for file in files:
            await file.close()
