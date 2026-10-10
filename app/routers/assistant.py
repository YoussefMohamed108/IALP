"""Per-account academic chat with deterministic, permission-checked tool routing."""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..access import require_course_access
from ..ai_progress import publish_progress, check_cancelled
from ..assistant_memory import require_conversation, remember_learning_preference, context_attachments, reuse_documents, selected_course_documents
from ..config import settings
from ..dependencies import CurrentUser, DB
from ..document_ingestion import IngestedDocument, ingest_upload, remove_ingested_files
from ..learning_runtime import add_course_context, persist_learning_result, prepare_learning_payload
from ..llm_preferences import get_llm_preference
from ..model_gateway import run_tool
from ..models import AIJob, AIJobAttachment, AssistantConversation, AssistantMessage, AssistantPreference, AuditLog, Role, ContentDocument, ContentChunk, utcnow
from ..rate_limit import reject_if_limited
from ..schemas import ToolRunRequest
from .tools import execute_tool, execute_tool_with_attachments, validate_tool_access


router = APIRouter(prefix="/api/assistant", tags=["academic assistant"])
Style = Literal["balanced", "concise", "step_by_step", "exam_focus"]
CHAT_COMMANDS = {
    "quiz": "quiz-generator", "quiz-generator": "quiz-generator", "mcq": "quiz-generator", "mcqs": "quiz-generator",
    "summary": "slide-summarizer", "summarize": "slide-summarizer", "slide-summarizer": "slide-summarizer", "slides": "slide-summarizer",
    "tutor": "tutoring-chatbot", "ask": "tutoring-chatbot", "tutoring-chatbot": "tutoring-chatbot",
}
DEDICATED_COMMANDS = frozenset({"grader", "automated-grader", "originality", "plagiarism-detector", "engagement", "engagement-detector", "dropout", "dropout-predictor", "path", "path-recommender", "adaptive", "adaptive-difficulty"})


class ChatRequest(BaseModel):
    course_id: int = Field(gt=0)
    prompt: str = Field(min_length=2, max_length=4_000)
    conversation_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    retry_message_id: int | None = Field(default=None, gt=0)


class StyleRequest(BaseModel):
    response_style: Style
    learning_preference: str | None = Field(default=None, max_length=300)
    memory_enabled: bool | None = None
    memory_notes: str | None = Field(default=None, max_length=300)
    language: Literal["English", "Arabic"] | None = None
    explanation_level: Literal["beginner", "intermediate", "advanced"] | None = None


class ContextRequest(BaseModel):
    document_ids: list[int] | None = Field(default=None, max_length=5)
    attachment_ids: list[int] | None = Field(default=None, max_length=5)


@router.patch("/conversations/{ident}/context")
def update_context(ident: str, payload: ContextRequest, user: CurrentUser, db: DB):
    row = db.scalar(select(AssistantConversation).where(AssistantConversation.id == ident, AssistantConversation.user_id == user.id))
    if not row:
        raise HTTPException(404, "Conversation not found")
    require_course_access(row.course_id, user, db)
    if payload.document_ids is not None and payload.attachment_ids is not None:
        raise HTTPException(422, "Choose either course lectures or this chat's attachments.")
    if "document_ids" in payload.model_fields_set:
        ids = list(dict.fromkeys(payload.document_ids or []))
        available = set(db.scalars(select(ContentDocument.id).where(ContentDocument.id.in_(ids),
            ContentDocument.course_id == row.course_id, ContentDocument.is_visible.is_(True), ContentDocument.status == "ready")))
        if set(ids) - available:
            raise HTTPException(404, "A selected lecture is not available in this course")
        row.context_document_ids = ids if payload.document_ids is not None else None
        row.context_job_id, row.context_attachment_ids = None, None
    if payload.attachment_ids is not None:
        available = {item.id for item in context_attachments(row, user, db, all_attachments=True)}
        if set(payload.attachment_ids) - available:
            raise HTTPException(404, "A selected attachment is not available in this chat")
        row.context_attachment_ids = list(dict.fromkeys(payload.attachment_ids))
        row.context_document_ids = []
    row.updated_at = utcnow()
    db.commit()
    return {"selected_document_ids": row.context_document_ids, "selected_attachment_ids": row.context_attachment_ids}


class ConversationRequest(BaseModel):
    course_id: int = Field(gt=0)
    title: str = Field(default="New chat", min_length=1, max_length=100)


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=100)


def _conversation_json(row):
    return {"id": row.id, "course_id": row.course_id, "title": row.title,
            "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat()}


@router.get("/conversations")
def list_conversations(course_id: int, user: CurrentUser, db: DB):
    require_course_access(course_id, user, db)
    rows = db.scalars(select(AssistantConversation).where(AssistantConversation.user_id == user.id,
        AssistantConversation.course_id == course_id).order_by(AssistantConversation.updated_at.desc()))
    return [_conversation_json(row) for row in rows]


@router.post("/conversations")
def create_conversation(payload: ConversationRequest, user: CurrentUser, db: DB):
    require_course_access(payload.course_id, user, db)
    if user.role == Role.ADVISOR:
        raise HTTPException(403, "Use the dedicated advisor controls.")
    row = AssistantConversation(id=uuid.uuid4().hex, user_id=user.id, course_id=payload.course_id,
                                title=payload.title.strip() or "New chat")
    db.add(row)
    db.commit()
    return _conversation_json(row)


@router.patch("/conversations/{ident}")
def rename_conversation(ident: str, payload: ConversationRename, user: CurrentUser, db: DB):
    row = db.scalar(select(AssistantConversation).where(AssistantConversation.id == ident, AssistantConversation.user_id == user.id))
    if not row:
        raise HTTPException(404, "Conversation not found")
    require_course_access(row.course_id, user, db)
    row.title = payload.title.strip() or "New chat"
    db.commit()
    return _conversation_json(row)


def parse_tool_command(prompt: str) -> tuple[str | None, str]:
    """A leading slash explicitly selects a chat tool; other slashes are ordinary text."""
    stripped = prompt.strip()
    if not stripped.startswith("/"):
        return None, stripped
    match = re.match(r"^/([a-z][a-z0-9-]*)(?:\s+|$)", stripped, re.I)
    command = match.group(1).casefold() if match else ""
    if command in DEDICATED_COMMANDS:
        raise HTTPException(422, f"/{command} uses the dedicated controls below the chat; it cannot run as a chat command.")
    slug = CHAT_COMMANDS.get(command)
    if slug is None:
        raise HTTPException(422, "Unknown chat command. Use /quiz, /summary, or /tutor, or remove the leading slash for automatic selection.")
    request = stripped[match.end():].strip()
    if not request:
        request = {
            "quiz-generator": "Make 5 MCQs based on the course lecture material",
            "slide-summarizer": "Summarize the course lecture material",
        }.get(slug, "")
    if not request:
        raise HTTPException(422, "Add a question after /tutor.")
    return slug, request


def route_tools(prompt: str, role: Role) -> list[str]:
    selected, prompt = parse_tool_command(prompt)
    if selected:
        return [selected]
    text = prompt.casefold()
    wants_summary = bool(re.search(r"\b(?:summari[sz]e|summary|study cards|key points|condense)\b", text))
    wants_quiz = bool(re.search(r"\b(?:quiz|mcqs?|multiple.choice|practice questions|generate questions|create questions|make questions)\b", text))
    selected = []
    if wants_summary:
        selected.append("slide-summarizer")
    if wants_quiz and role in {Role.ADMIN, Role.TEACHER, Role.STUDENT}:
        selected.append("quiz-generator")
    return selected or ["tutoring-chatbot"]


def route_prompt(prompt: str, role: Role) -> str:
    """Retain the single-tool helper for callers that need just the first route."""
    return route_tools(prompt, role)[0]


def _style(user, db):
    record = db.get(AssistantPreference, user.id)
    return record.response_style if record else "balanced"


def _learning_preference(user, db):
    record = db.get(AssistantPreference, user.id)
    if not record:
        return ""
    return "\n".join(filter(None, [record.learning_preference, record.memory_notes if record.memory_enabled else "",
        f"Respond in {record.language or 'English'} at {record.explanation_level or 'intermediate'} level.",
        f"Preferred answer length/style: {record.response_style}."]))[:700]


def _preferences(record):
    return {"response_style": record.response_style if record else "balanced",
            "learning_preference": record.learning_preference if record else "",
            "memory_enabled": record.memory_enabled if record else True,
            "memory_notes": record.memory_notes if record else "",
            "language": record.language if record else "English", "explanation_level": record.explanation_level if record else "intermediate"}


@router.get("/preferences")
def get_preferences(user: CurrentUser, db: DB):
    return _preferences(db.get(AssistantPreference, user.id))


@router.put("/preferences")
def set_preferences(payload: StyleRequest, user: CurrentUser, db: DB):
    record = db.get(AssistantPreference, user.id) or AssistantPreference(user_id=user.id)
    record.response_style = payload.response_style
    if payload.learning_preference is not None:
        record.learning_preference = payload.learning_preference.strip()
    if payload.memory_enabled is not None:
        record.memory_enabled = payload.memory_enabled
    if payload.memory_notes is not None:
        record.memory_notes = payload.memory_notes.strip()
    if payload.language is not None:
        record.language = payload.language
    if payload.explanation_level is not None:
        record.explanation_level = payload.explanation_level
    db.add(record)
    db.commit()
    return _preferences(record)


@router.get("/messages")
def list_messages(course_id: int, user: CurrentUser, db: DB, conversation_id: str | None = None, before_id: int | None = None):
    require_course_access(course_id, user, db)
    query = select(AssistantMessage).where(AssistantMessage.user_id == user.id, AssistantMessage.course_id == course_id)
    if conversation_id:
        require_conversation(conversation_id, course_id, user, db)
        query = query.where(AssistantMessage.conversation_id == conversation_id)
    if before_id:
        query = query.where(AssistantMessage.id < before_id)
    rows = list(db.scalars(query.order_by(AssistantMessage.id.desc()).limit(60)))
    return [_serialize(row) for row in reversed(rows)]


@router.get("/context")
def saved_chat_context(course_id: int, user: CurrentUser, db: DB, conversation_id: str | None = None):
    require_course_access(course_id, user, db)
    conversation = require_conversation(conversation_id, course_id, user, db) if conversation_id else None
    documents = list(db.scalars(select(ContentDocument).where(
        ContentDocument.course_id == course_id, ContentDocument.is_visible.is_(True), ContentDocument.status == "ready",
    ).order_by(ContentDocument.created_at.desc(), ContentDocument.id.desc()).limit(100)))
    return {"documents": [{"id": item.id, "name": item.original_name, "status": item.status,
                          "visual_status": item.visual_status, "visual_detail": item.visual_detail,
                          "characters": item.extracted_characters} for item in documents
                          if db.scalar(select(ContentChunk.id).where(ContentChunk.document_id == item.id,
                                           ContentChunk.course_id == course_id).limit(1))], "limit": 5,
            "conversation_documents": [{"id": item.id, "name": item.original_name, "characters": item.extracted_characters,
                "visual_status": item.visual_status, "visual_detail": item.visual_detail} for item in context_attachments(conversation, user, db)],
            "selected_document_ids": conversation.context_document_ids if conversation else None,
            "attachment_limits": {"count": settings.max_tool_attachments, "megabytes": settings.max_upload_mb}}


def _serialize(row: AssistantMessage) -> dict:
    return {"id": row.id, "role": row.role, "content": row.content, "tool": row.tool_slug,
            "result": row.result, "source": row.source, "created_at": row.created_at.isoformat(), "conversation_id": row.conversation_id}


def _history_content(item):
    """Keep generated question/answer context, not just 'Created 10 questions'."""
    parts = [item.content or ""]
    if item.role == "assistant" and item.result:
        outputs = item.result.get("outputs") or [{"result": item.result}]
        for output in outputs:
            result = output.get("result") or {}
            if result.get("summary"):
                parts.append(str(result["summary"]))
            for index, question in enumerate(result.get("questions") or [], 1):
                parts.append(f"Question {index}: {question.get('prompt', '')}\nOptions: {question.get('options', [])}\nAnswer: {question.get('answer', '')}\nRationale: {question.get('rationale', '')}")
    return "\n".join(parts)[:6000]


def _tool_input(prompt: str, slug: str, style: str, learning_preference: str, history: list[AssistantMessage]) -> dict:
    data = {"topic": prompt[:200], "question": prompt, "text": prompt, "learning_preference": learning_preference}
    if slug == "quiz-generator":
        subject = re.search(r"\b(?:about|on|for)\s+(.+?)[.?!]?\s*$", prompt, re.I)
        if subject and subject.group(1).strip().casefold() not in {"it", "this", "that", "the lecture", "this lecture"}:
            data["topic"] = subject.group(1).strip()[:200]
        elif re.search(r"\b(?:lecture|slide|attached)\b", prompt, re.I):
            data["topic"] = "course lecture"
        match = re.search(r"\b([1-9]|[12]\d|30)\s*(?:mcqs?|questions?|items?)\b", prompt, re.I)
        data["question_count"] = int(match.group(1)) if match else (3 if style == "concise" else 5)
        if re.search(r"\b(mcqs?|multiple.choice)\b", prompt, re.I):
            data["question_types"] = ["mcq"]
        if style == "exam_focus":
            data["bloom_levels"] = ["understand", "apply"]
    elif slug == "slide-summarizer":
        data["max_key_points"] = 3 if style == "concise" else 5
        data["max_study_cards"] = 2 if style == "concise" else 5
    elif slug == "tutoring-chatbot":
        data["mode"] = {"balanced": "socratic", "concise": "explain", "step_by_step": "hint", "exam_focus": "socratic"}[style]
        data["history"] = [{"role": "student" if item.role == "user" else "assistant", "content": _history_content(item)}
                           for item in history[-8:] if item.content]
    return data


def _recent(user, course_id, db, conversation=None):
    query = select(AssistantMessage).where(AssistantMessage.user_id == user.id, AssistantMessage.course_id == course_id)
    if conversation:
        query = query.where(AssistantMessage.conversation_id == conversation.id)
    return list(reversed(list(db.scalars(query.order_by(AssistantMessage.id.desc()).limit(8)))))


def retry_quiz(ident, course_id, conversation_id, user, db):
    message = db.scalar(select(AssistantMessage).where(AssistantMessage.id == ident,
        AssistantMessage.user_id == user.id, AssistantMessage.course_id == course_id,
        AssistantMessage.conversation_id == conversation_id, AssistantMessage.role == "assistant"))
    if not message:
        raise HTTPException(404, "Quiz response not found")
    result = message.result or {}
    if message.tool_slug == "assistant-combined":
        result = next((item["result"] for item in result.get("outputs", []) if item.get("tool") == "quiz-generator"), {})
    count = int(result.get("requested_count", 0))
    if not result.get("grounded") or not result.get("partial") or not 1 <= len(result.get("questions", [])) < count <= 30:
        raise HTTPException(422, "This response has no remaining validated quiz questions to retry.")
    return result


async def _respond(course_id: int, prompt: str, files: list[UploadFile], user, db, conversation_id=None, retry_message_id=None):
    if len(prompt.strip()) < 2:
        raise HTTPException(422, "Enter a question or request before sending")
    require_course_access(course_id, user, db)
    conversation = require_conversation(conversation_id, course_id, user, db) if conversation_id else None
    previous_quiz = retry_quiz(retry_message_id, course_id, conversation_id, user, db) if retry_message_id else None
    selected, tool_prompt = parse_tool_command(prompt)
    slugs = [selected] if selected else route_tools(tool_prompt, user.role)
    if previous_quiz:
        slugs = ["quiz-generator"]
    slug = slugs[0]
    if user.role == Role.ADVISOR:
        raise HTTPException(403, "Advisor tools use the dedicated risk and analytics controls.")
    if slug == "tutoring-chatbot" and re.search(r"\b(?:grade|grading|mark|score)\b", tool_prompt, re.I) and user.role in {Role.ADMIN, Role.TEACHER}:
        return _save_pair(user, course_id, prompt, "Use the Automated grader control below for a pre-score. It needs a clear student submission and rubric or reference material, and a teacher must review the result before publishing a grade.", None, None, None, db, conversation)
    if slug == "tutoring-chatbot" and user.role not in {Role.ADMIN, Role.TEACHER, Role.STUDENT}:
        raise HTTPException(403, "No chat tool is available for this role")
    remember_learning_preference(tool_prompt, user, db)
    history = _recent(user, course_id, db, conversation)
    reused = await reuse_documents(conversation, user, db) if not files else []
    selected_documents = selected_course_documents(conversation, db) if not files and not reused else None
    if len(slugs) > 1:
        return await _respond_combined(course_id, prompt, files, slugs, history, user, db, conversation, reused, selected_documents)
    data = _tool_input(tool_prompt, slug, _style(user, db), _learning_preference(user, db), history)
    if previous_quiz:
        original_quiz = previous_quiz.get("presentation_original", previous_quiz)
        data.update(question_count=previous_quiz["requested_count"] - len(previous_quiz["questions"]),
            exclude_prompts=[item["prompt"] for item in original_quiz["questions"]],
            question_types=list(dict.fromkeys(item.get("type", "mcq") for item in original_quiz["questions"])), topic="course lecture")
    if reused:
        data["documents"] = [document.model_context() for document in reused]
    if selected_documents is not None:
        data.update(documents=selected_documents, context_selected=True)
    if files:
        output = await execute_tool_with_attachments(slug, user, db, course_id=course_id, input=json.dumps(data), files=files, require_model_output=slug == "quiz-generator")
    else:
        output = await execute_tool(slug, ToolRunRequest(course_id=course_id, input=data, require_model_output=slug == "quiz-generator"), user, db)
    result = output["result"]
    if slug == "quiz-generator":
        result = {**result, "requested_count": data["question_count"], "generated_count": len(result.get("questions", []))}
        if previous_quiz:
            prompts = {item["prompt"].strip().casefold() for item in original_quiz["questions"]}
            original_result = result.get("presentation_original", result)
            addition_indices = [index for index, item in enumerate(original_result.get("questions", [])) if item["prompt"].strip().casefold() not in prompts]
            additions = [result["questions"][index] for index in addition_indices]
            questions = (previous_quiz["questions"] + additions)[:previous_quiz["requested_count"]]
            questions = [{**item, "id": f"q{index + 1}"} for index, item in enumerate(questions)]
            partial = len(questions) < previous_quiz["requested_count"]
            result.update(questions=questions, requested_count=previous_quiz["requested_count"], generated_count=len(questions), partial=partial,
                notice=f"{len(questions)} of {previous_quiz['requested_count']} questions validated. Earlier validated questions were kept." + (" Some questions still need clearer lecture evidence." if partial else ""))
            result["sources"] = list(dict.fromkeys(previous_quiz.get("sources", []) + result.get("sources", [])))
            if "presentation_original" in previous_quiz or "presentation_original" in result:
                original_questions = (original_quiz["questions"] + [original_result["questions"][index] for index in addition_indices])[:previous_quiz["requested_count"]]
                result["presentation_original"] = {key: value for key, value in result.items() if not key.startswith("presentation_")}
                result["presentation_original"]["questions"] = [{**item, "id": f"q{index + 1}"} for index, item in enumerate(original_questions)]
                if previous_quiz.get("presentation_language") != result.get("presentation_language"):
                    result["presentation_language"] = "mixed"
                    result["presentation_notice"] = "Previously accepted questions were preserved in their original presentation. New questions use your current language preference; the grounded English originals are available below."
    if files and conversation and output.get("job_id"):
        conversation.context_job_id = output["job_id"]
        conversation.context_document_ids, conversation.context_attachment_ids = [], None
    if output.get("attachments"):
        result = {**result, "visual_documents": output["attachments"]}
    if slug == "tutoring-chatbot":
        answer = result.get("answer", "No answer was generated.")
    elif slug == "slide-summarizer":
        answer = result.get("summary", "No summary was generated.")
    else:
        answer = f"Created {len(result.get('questions', []))} practice questions. Review the answers below."
    return _save_pair(user, course_id, prompt, answer, slug, result, output["source"], db, conversation)


async def _respond_combined(course_id, prompt, files, slugs, history, user, db, conversation=None, reused=None, selected_documents=None):
    """Ingest once, infer concurrently, then save one ordered chat result and audit job."""
    if len(files) > settings.max_tool_attachments:
        raise HTTPException(422, f"A maximum of {settings.max_tool_attachments} attachments is allowed")
    documents: list[IngestedDocument] = list(reused or [])
    new_documents: list[IngestedDocument] = []
    committed = False
    try:
        for slug in slugs:
            reject_if_limited(f"ai:{user.id}", limit=30, window_seconds=60)
            validate_tool_access(slug, user, db, course_id)
        for file in files:
            publish_progress("reading", detail=f"Reading {file.filename}; cached extraction is reused when available")
            document = await ingest_upload(file)
            documents.append(document)
            new_documents.append(document)
        if not files:
            publish_progress("reading", detail="Reusing saved course lecture evidence")
        inputs = []
        for slug in slugs:
            payload = _tool_input(prompt, slug, _style(user, db), _learning_preference(user, db), history)
            if documents:
                payload["documents"] = [document.model_context() for document in documents]
            elif selected_documents is not None:
                payload.update(documents=selected_documents, context_selected=True)
            else:
                payload = await add_course_context(slug, payload, course_id, db)
            payload, student_id = prepare_learning_payload(slug, payload, course_id, user, db)
            inputs.append((slug, payload, student_id))
        llm_settings = get_llm_preference(user, db)
        responses = await asyncio.gather(
            *(run_tool(slug, payload, llm_settings=llm_settings, require_model_output=slug == "quiz-generator") for slug, payload, _ in inputs),
            return_exceptions=True,
        )
        outputs = []
        errors = []
        for (slug, payload, student_id), response in zip(inputs, responses, strict=True):
            if isinstance(response, BaseException):
                detail = response.detail if isinstance(response, HTTPException) else str(response) if isinstance(response, ValueError) else "The tool could not complete this request."
                errors.append({"tool": slug, "message": str(detail)})
                continue
            result, latency, source = response
            if slug == "quiz-generator":
                result = {**result, "requested_count": payload["question_count"], "generated_count": len(result.get("questions", []))}
            outputs.append({"tool": slug, "result": result, "source": source, "latency_ms": latency})
            persist_learning_result(slug, payload, result, course_id, student_id, db)
        if not outputs:
            raise HTTPException(422, "; ".join(f"{item['tool']}: {item['message']}" for item in errors))
        combined = {"outputs": outputs, "errors": errors, "visual_documents": [
            {"name": document.original_name, "visual_status": document.visual_status, "visual_detail": document.visual_detail}
            for document in documents
        ]}
        job = AIJob(module="assistant-combined", requested_by_id=user.id, course_id=course_id,
                    input_data={"prompt": prompt, "tools": slugs, "attachments": [
                        {"name": document.original_name, "checksum_sha256": document.checksum_sha256, "extracted_characters": len(document.text)} for document in documents]},
                    output_data=combined, latency_ms=max(item["latency_ms"] for item in outputs))
        db.add(job)
        db.flush()
        for document in new_documents:
            db.add(AIJobAttachment(job_id=job.id, original_name=document.original_name, storage_key=document.storage_key,
                                   mime_type=document.mime_type, size_bytes=document.size_bytes, checksum_sha256=document.checksum_sha256,
                                   extracted_characters=len(document.text), section_count=document.section_count, image_count=document.image_count,
                                   visual_status=document.visual_status, visual_detail=document.visual_detail))
        db.add(AuditLog(actor_id=user.id, action="ai_assistant.run_combined", target_type="ai_job", target_id=str(job.id),
                        details={"modules": slugs, "course_id": course_id, "attachment_count": len(documents)}))
        answer = "Your summary and practice questions are ready below." if not errors else "Some requested tools completed; see the results and the reported issues below."
        if new_documents and conversation:
            conversation.context_job_id = job.id
            conversation.context_document_ids, conversation.context_attachment_ids = [], None
        saved = _save_pair(user, course_id, prompt, answer, "assistant-combined", combined, "combined", db, conversation)
        committed = True
        return saved
    except Exception:
        db.rollback()
        if not committed:
            remove_ingested_files(new_documents)
        raise
    finally:
        for file in files:
            await file.close()


def _save_pair(user, course_id, prompt, answer, slug, result, source, db, conversation=None):
    check_cancelled()
    ident = conversation.id if conversation else None
    if conversation:
        if conversation.title == "New chat":
            conversation.title = " ".join(prompt.split())[:100]
        conversation.updated_at = utcnow()
    db.add(AssistantMessage(user_id=user.id, course_id=course_id, conversation_id=ident, role="user", content=prompt))
    reply = AssistantMessage(user_id=user.id, course_id=course_id, role="assistant", content=answer,
                             tool_slug=slug, result=result, source=source, conversation_id=ident)
    db.add(reply)
    db.commit()
    db.refresh(reply)
    return _serialize(reply)


@router.post("/messages")
async def send_message(payload: ChatRequest, user: CurrentUser, db: DB):
    return await _respond(payload.course_id, payload.prompt.strip(), [], user, db, payload.conversation_id, payload.retry_message_id)


@router.post("/messages-with-attachments")
async def send_message_with_attachments(user: CurrentUser, db: DB,
                                        course_id: int = Form(...), prompt: str = Form(...),
                                        files: list[UploadFile] = File(...), conversation_id: str | None = Form(None)):
    validated = ChatRequest(course_id=course_id, prompt=prompt, conversation_id=conversation_id)
    return await _respond(validated.course_id, validated.prompt.strip(), files, user, db, validated.conversation_id)
