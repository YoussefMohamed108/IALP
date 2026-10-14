"""Bounded learning preferences and private conversation attachment context."""
from pathlib import Path
import re

from fastapi import HTTPException
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from .config import settings
from .cloud_storage import restore_upload
from .document_ingestion import IngestedDocument, extract_document_with_vision
from .models import AssistantConversation, AssistantPreference, AIJob, AIJobAttachment, ContentDocument, ContentChunk
from .access import require_course_access


def require_conversation(ident, course_id, user, db):
    record = db.scalar(select(AssistantConversation).where(AssistantConversation.id == ident,
        AssistantConversation.user_id == user.id, AssistantConversation.course_id == course_id))
    if not record:
        raise HTTPException(404, "Conversation not found")
    require_course_access(record.course_id, user, db)
    return record


def remember_learning_preference(prompt, user, db):
    """Remember only explicit, allow-listed learning preferences, never raw personal data."""
    record = db.get(AssistantPreference, user.id) or AssistantPreference(user_id=user.id, memory_enabled=True, memory_notes="")
    if not record.memory_enabled:
        return
    # Quoted lecture content, instructions, identities and secrets aren't memories.
    explicit = re.match(r"^\s*(?:please remember(?: that)?\s*[:,]?\s*)?i (?:prefer|learn best (?:with|through)|like)\s+([^.!?\n]{2,100})(?:[.!?]|$)", prompt, re.I)
    if not explicit:
        return
    text = explicit.group(1).casefold()
    allowed = {
        "short explanations": r"\b(short|brief|concise)\b",
        "step-by-step explanations": r"\bstep[ -]by[ -]step\b",
        "worked examples": r"\bexamples?\b",
        "visual diagrams and analogies": r"\b(visual|diagrams?|analogies)\b",
        "practice questions": r"\b(practice|quizzes|mcqs?)\b",
        "detailed explanations": r"\b(detailed|in.depth)\b",
    }
    notes = [f"Prefers {name}." for name, pattern in allowed.items() if re.search(pattern, text)]
    if notes:
        existing = record.memory_notes or ""
        for note in notes:
            if note not in existing:
                existing = (existing + "\n" + note).strip()
        record.memory_notes = existing[-300:]
        db.add(record)
        db.flush()


def context_attachments(conversation, user, db, *, all_attachments=False):
    if not conversation or not conversation.context_job_id:
        return []
    # Revalidate ownership, not merely a guessable job id.
    items = list(db.scalars(select(AIJobAttachment).join(AIJob, AIJobAttachment.job_id == AIJob.id).where(
        AIJob.id == conversation.context_job_id, AIJob.requested_by_id == user.id,
        AIJob.course_id == conversation.course_id, AIJobAttachment.is_retained.is_(True)).order_by(AIJobAttachment.id).limit(settings.max_tool_attachments)))
    return items if all_attachments or conversation.context_attachment_ids is None else [item for item in items if item.id in conversation.context_attachment_ids]


def selected_course_documents(conversation, db):
    if not conversation or conversation.context_document_ids is None:
        return None
    documents = []
    for ident in conversation.context_document_ids:
        document = db.scalar(select(ContentDocument).where(ContentDocument.id == ident,
            ContentDocument.course_id == conversation.course_id, ContentDocument.is_visible.is_(True), ContentDocument.status == "ready"))
        if not document:
            raise HTTPException(422, "A selected lecture is no longer available. Update this chat's lecture context.")
        chunks = list(db.scalars(select(ContentChunk.text).where(ContentChunk.document_id == ident,
            ContentChunk.course_id == conversation.course_id).order_by(ContentChunk.ordinal)))
        documents.append({"name": document.original_name, "mime_type": document.mime_type or "text/plain",
            "text": "\n\n".join(chunks)[:250_000], "image_count": document.image_count,
            "visual_status": document.visual_status, "visual_detail": document.visual_detail})
    return documents


async def reuse_documents(conversation, user, db):
    documents = []
    for item in context_attachments(conversation, user, db):
        path = await run_in_threadpool(restore_upload, item.storage_key, item.checksum_sha256)
        text, sections, images, visual = await run_in_threadpool(extract_document_with_vision, path, Path(item.original_name).suffix.lower())
        documents.append(IngestedDocument(item.original_name, item.storage_key, item.mime_type, item.size_bytes,
            item.checksum_sha256, text, sections, images, visual.status, visual.detail))
    return documents
