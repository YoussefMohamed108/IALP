from __future__ import annotations

import hashlib
import json

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select

from ..access import require_course_access
from ..ai_progress import publish_progress
from ..attachment_policy import retain_ai_attachments
from ..config import settings
from ..dependencies import CurrentUser, DB
from ..document_ingestion import IngestedDocument, ingest_upload, remove_ingested_files
from ..learning_runtime import add_course_context, persist_learning_result, prepare_learning_payload
from ..model_gateway import TOOL_MAP, TOOLS, run_tool
from ..models import AIJob, AIJobAttachment, AuditLog, ContentChunk, ContentDocument, ModelFeedback, Role, StudentProfile
from ..rate_limit import reject_if_limited
from ..schemas import ModelFeedbackCreate, ToolRunRequest


router = APIRouter(prefix="/api/tools", tags=["ai-tools"])


@router.post("/jobs/{job_id}/feedback")
def submit_model_feedback(job_id: int, payload: ModelFeedbackCreate, user: CurrentUser, db: DB):
    if user.role not in {Role.ADMIN, Role.TEACHER, Role.ADVISOR}:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only staff can review model output")
    job = db.get(AIJob, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "AI job not found")
    if job.course_id is not None:
        require_course_access(job.course_id, user, db)
    feedback = ModelFeedback(job_id=job.id, reviewer_id=user.id, module=job.module, **payload.model_dump())
    db.add(feedback)
    db.add(AuditLog(actor_id=user.id, action="ai_job.feedback", target_type="ai_job", target_id=str(job.id), details={"approved": payload.approved, "module": job.module}))
    db.commit()
    return {"id": feedback.id, "job_id": job.id, "status": "recorded"}


def privacy_safe_input(slug: str, payload: dict) -> dict:
    if slug == "engagement-detector":
        return {
            "student_id": payload.get("student_id"),
            "course_id": payload.get("course_id"),
            "consent": bool(payload.get("consent")),
            "signals": payload.get("signals") or {},
            "snapshot_provided": bool(payload.get("image_base64") or payload.get("image_frames_base64")),
        }
    if slug != "plagiarism-detector":
        stored = {key: value for key, value in payload.items() if key not in {"documents", "history", "image_base64"}}
        if payload.get("documents"):
            stored["documents"] = [{"name": doc.get("name", "lecture"),
                                    "text_characters": len(str(doc.get("text", ""))),
                                    "text_sha256": hashlib.sha256(str(doc.get("text", "")).encode()).hexdigest()}
                                   for doc in payload["documents"]]
        return stored
    text = str(payload.get("text") or "")
    return {
        "submission_name": payload.get("submission_name", "Pasted submission"),
        "text_characters": len(text),
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None,
        "include_ai_likelihood": payload.get("include_ai_likelihood", True),
    }


def add_course_originality_references(slug: str, payload: dict, course_id: int | None, db: DB) -> dict:
    if slug != "plagiarism-detector" or course_id is None:
        return payload
    documents = list(payload.get("documents") or [])
    remaining = max(0, 10 - len(documents))
    if not remaining:
        return payload
    course_documents = list(db.scalars(
        select(ContentDocument)
        .where(ContentDocument.course_id == course_id, ContentDocument.is_visible.is_(True), ContentDocument.status == "ready")
        .order_by(ContentDocument.id)
        .limit(remaining)
    ))
    if not course_documents:
        return payload
    grouped = {
        document.id: {"name": f"Course material: {document.original_name}", "mime_type": document.mime_type, "parts": [], "characters": 0}
        for document in course_documents
    }
    chunks = db.execute(
        select(ContentChunk.document_id, ContentChunk.text)
        .where(ContentChunk.document_id.in_(grouped))
        .order_by(ContentChunk.document_id, ContentChunk.ordinal)
    )
    for document_id, chunk_text in chunks:
        entry = grouped[document_id]
        available = 60_000 - entry["characters"]
        if available > 0:
            value = chunk_text[:available]
            entry["parts"].append(value)
            entry["characters"] += len(value)
    for entry in grouped.values():
        documents.append({"name": entry["name"], "mime_type": entry["mime_type"], "text": "\n".join(entry["parts"])[:60_000]})
    return {**payload, "documents": documents}


@router.get("")
def list_tools(user: CurrentUser):
    return [{"slug": tool.slug, "name": tool.name, "description": tool.description, "icon": tool.icon, "attachment_types": ["pdf", "pptx", "docx"]} for tool in TOOLS if (user.can_advise if tool.slug == "dropout-predictor" else user.role in tool.roles)]


def validate_tool_access(slug: str, user: CurrentUser, db: DB, course_id: int | None = None):
    tool = TOOL_MAP.get(slug)
    if not tool:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "AI module not found")
    if not (user.can_advise if slug == "dropout-predictor" else user.role in tool.roles):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This tool is not available for your role")
    from ..startup import startup_status
    from ..llm_preferences import LLM_TOOLS, get_llm_preference
    external_model = slug in LLM_TOOLS and get_llm_preference(user, db)["provider"] in {"ollama", "gemini"}
    if startup_status()["loading"] and not external_model:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "AI tools are still preparing. You can use courses and materials now; try this tool shortly.")
    if course_id is not None:
        require_course_access(course_id, user, db)
    if slug == "engagement-detector":
        if user.role != Role.STUDENT:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Engagement processing is available only to the consenting student")
        profile = db.get(StudentProfile, user.id)
        if not profile or not profile.webcam_consent:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Enable explicit engagement consent before using this tool")
    return tool


@router.post("/{slug}/run")
async def execute_tool(slug: str, payload: ToolRunRequest, user: CurrentUser, db: DB):
    reject_if_limited(f"ai:{user.id}", limit=30, window_seconds=60)
    validate_tool_access(slug, user, db, payload.course_id)
    if slug == "dropout-predictor":
        from ..models import AdvisorAssignment
        if not db.scalar(select(AdvisorAssignment.id).where(AdvisorAssignment.advisor_id == user.id,
                AdvisorAssignment.student_id == payload.input.get("student_id"))):
            raise HTTPException(403, "Select one of your assigned advisees. Risk assessment is not available for other students.")
    if slug == "plagiarism-detector" and not str(payload.input.get("text") or "").strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Paste submission text or upload the submission as the first attachment")
    model_payload = add_course_originality_references(slug, payload.input, payload.course_id, db)
    publish_progress("reading", detail="Reusing saved course lecture evidence")
    model_payload = await add_course_context(slug, model_payload, payload.course_id, db)
    try:
        model_payload, student_id = prepare_learning_payload(slug, model_payload, payload.course_id, user, db)
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    from ..llm_preferences import LLM_TOOLS, get_llm_preference
    options = {"llm_settings": get_llm_preference(user, db)} if slug in LLM_TOOLS else {}
    if payload.require_model_output:
        options["require_model_output"] = True
    try:
        result, latency, source = await run_tool(slug, model_payload, **options)
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    job = AIJob(module=slug, requested_by_id=user.id, course_id=payload.course_id, input_data=privacy_safe_input(slug, model_payload), output_data=result, latency_ms=latency)
    db.add(job)
    persist_learning_result(slug, model_payload, result, payload.course_id, student_id, db)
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
    require_model_output: bool = Form(False),
):
    reject_if_limited(f"ai:{user.id}", limit=30, window_seconds=60)
    validate_tool_access(slug, user, db, course_id)
    if slug == "dropout-predictor":
        raise HTTPException(422, "Use the assigned-student risk assessment form. Lecture attachments cannot provide a student risk assessment.")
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
            publish_progress("reading", detail=f"Reading {file.filename}; cached extraction is reused when available")
            documents.append(await ingest_upload(file))
        model_payload = {**payload, "course_id": course_id, "documents": [document.model_context() for document in documents]}
        model_payload = add_course_originality_references(slug, model_payload, course_id, db)
        model_payload, student_id = prepare_learning_payload(slug, model_payload, course_id, user, db)
        from ..llm_preferences import LLM_TOOLS, get_llm_preference
        options = {"llm_settings": get_llm_preference(user, db)} if slug in LLM_TOOLS else {}
        if require_model_output:
            options["require_model_output"] = True
        try:
            result, latency, source = await run_tool(slug, model_payload, **options)
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
        stored_input = {**privacy_safe_input(slug, payload), "attachments": [{"name": document.original_name, "checksum_sha256": document.checksum_sha256, "extracted_characters": len(document.text)} for document in documents]}
        job = AIJob(module=slug, requested_by_id=user.id, course_id=course_id, input_data=stored_input, output_data=result, latency_ms=latency)
        db.add(job)
        db.flush()
        for document in documents:
            db.add(AIJobAttachment(job_id=job.id, original_name=document.original_name, storage_key=document.storage_key, mime_type=document.mime_type, size_bytes=document.size_bytes, checksum_sha256=document.checksum_sha256, extracted_characters=len(document.text), section_count=document.section_count, image_count=document.image_count,
                                  visual_status=document.visual_status, visual_detail=document.visual_detail, is_retained=retain_ai_attachments()))
        db.add(AuditLog(actor_id=user.id, action="ai_tool.run_with_attachments", target_type="ai_job", target_id=str(job.id), details={"module": slug, "course_id": course_id, "attachment_count": len(documents)}))
        persist_learning_result(slug, model_payload, result, course_id, student_id, db)
        db.commit()
        return {
            "job_id": job.id,
            "module": slug,
            "source": source,
            "latency_ms": latency,
            "attachment_notice": "AI uploads are deleted after processing. Reattach them for a new lecture-based request." if not retain_ai_attachments() else "",
            "result": result,
            "attachments": [{"name": document.original_name, "mime_type": document.mime_type, "size_bytes": document.size_bytes, "characters": len(document.text), "sections": document.section_count, "images": document.image_count, "status": "extracted", "visual_status": document.visual_status, "visual_detail": document.visual_detail} for document in documents],
        }
    except Exception:
        db.rollback()
        remove_ingested_files(documents)
        raise
    finally:
        if not retain_ai_attachments():
            remove_ingested_files(documents)
        for file in files:
            await file.close()
