"""Short authenticated submissions and polling for slow, local AI inference.

Single-process prototype queue: one model operation at a time, four admitted
requests maximum. A restart fails interrupted tasks honestly rather than
pretending they completed. Existing tool/role/consent checks remain authoritative.
"""
from __future__ import annotations

import asyncio
from threading import BoundedSemaphore, RLock, Event
from contextlib import asynccontextmanager
import uuid
import time
from copy import deepcopy

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from sqlalchemy import select, update
from starlette.datastructures import Headers

from ..access import require_course_access
from ..ai_progress import progress_sink, publish_progress, cancel_signal, check_cancelled, RequestCancelled
from ..config import settings
from ..database import SessionLocal
from ..dependencies import CurrentUser, DB
from ..document_ingestion import SUPPORTED_DOCUMENTS, store_upload
from ..models import User, WebTask
from ..rate_limit import reject_if_limited
from ..schemas import ToolRunRequest
from . import assistant, tools

router = APIRouter(prefix="/api/web/tasks", tags=["background AI requests"])
_capacity = BoundedSemaphore(4)
_inference = asyncio.Semaphore(1)
_running: set[asyncio.Task] = set()
_progress: dict[str, dict] = {}
_progress_lock = RLock()
_cancellations: dict[str, Event] = {}
_cancel_waiters: dict[str, asyncio.Event] = {}


@asynccontextmanager
async def inference_slot(task_id):
    acquired = False
    slot = asyncio.create_task(_inference.acquire())
    cancelled = asyncio.create_task(_cancel_waiters[task_id].wait())
    try:
        await asyncio.wait([slot, cancelled], return_when=asyncio.FIRST_COMPLETED)
        acquired = slot.done() and not slot.cancelled() and slot.exception() is None
        check_cancelled()
        yield
    finally:
        for future in (slot, cancelled):
            if not future.done():
                future.cancel()
        await asyncio.gather(slot, cancelled, return_exceptions=True)
        # A slot may have been granted while cancellation was being handled.
        acquired = acquired or (slot.done() and not slot.cancelled() and slot.exception() is None)
        if acquired:
            _inference.release()


def recover_interrupted_tasks():
    with SessionLocal() as db:
        db.execute(update(WebTask).where(WebTask.status.in_(["queued", "running", "cancelling"]))
                   .values(status="failed", error="The backend restarted. Please submit the request again."))
        db.commit()


async def close_tasks():
    for task in list(_running):
        task.cancel()
    await asyncio.gather(*list(_running), return_exceptions=True)


def _check(kind, slug, course_id, prompt, user, db):
    if kind == "assistant":
        assistant.ChatRequest(course_id=course_id, prompt=prompt)
        require_course_access(course_id, user, db)
        if user.role not in assistant.CHAT_ROLES:
            raise HTTPException(403, "The course assistant is available to students and lecturers only.")
        selected, text = assistant.parse_tool_command(prompt)
        for tool in [selected] if selected else assistant.route_tools(text, user.role):
            tools.validate_tool_access(tool, user, db, course_id)
    else:
        tools.validate_tool_access(slug, user, db, course_id)
    reject_if_limited(f"web-ai:{user.id}", limit=10, window_seconds=60)


async def _execute(task_id, user_id, kind, slug, payload, stored):
    files = []
    def receive(event):
        with _progress_lock:
            _receive(event)
    def _receive(event):
        progress = _progress[task_id]
        progress["stage"] = event["stage"]
        progress["detail"] = event.get("detail", "")
        tool = event.get("tool")
        if tool:
            progress["tools"][tool] = event["stage"]
        if event["stage"] == "completed" and tool and "result" in event:
            progress["outputs"] = [item for item in progress["outputs"] if item["tool"] != tool] + [
                {"tool": tool, "result": deepcopy(event["result"]), "source": event.get("source", "local")}]
    with _progress_lock:
        _progress[task_id] = {"stage": "queued", "detail": "Waiting for the backend", "tools": {}, "outputs": [], "started": time.monotonic()}
    context_token = progress_sink.set(receive)
    cancel_token = cancel_signal.set(_cancellations[task_id])
    try:
        async with inference_slot(task_id):
            with SessionLocal() as db:
                record = db.get(WebTask, task_id)
                user = db.get(User, user_id)
                if not user or not user.is_active:
                    raise HTTPException(403, "This account is no longer active.")
                record.status = "running"
                db.commit()
                publish_progress("preparing", detail="Preparing course evidence")
                files = [UploadFile(filename=item.original_name, file=item.target.open("rb"),
                                    headers=Headers({"content-type": SUPPORTED_DOCUMENTS[item.extension]}))
                         for item in stored]
                if kind == "assistant":
                    extra = {"conversation_id": payload["conversation_id"]} if payload.get("conversation_id") else {}
                    if payload.get("retry_message_id"):
                        extra["retry_message_id"] = payload["retry_message_id"]
                    result = await assistant._respond(payload["course_id"], payload["prompt"], files, user, db, **extra)
                elif files:
                    import json
                    result = await tools.execute_tool_with_attachments(slug, user, db, course_id=payload["course_id"],
                        input=json.dumps(payload["input"]), files=files,
                        require_model_output=payload.get("require_model_output", False))
                else:
                    result = await tools.execute_tool(slug, ToolRunRequest.model_validate(payload), user, db)
                check_cancelled()
                record.status = "completed"
                record.output = result
                db.commit()
    except BaseException as exc:
        with SessionLocal() as db:
            record = db.get(WebTask, task_id)
            if record:
                record.status = "cancelled" if isinstance(exc, RequestCancelled) else "failed"
                record.error = (str(exc.detail) if isinstance(exc, HTTPException) else
                                str(exc) if isinstance(exc, RequestCancelled) else
                                "The request was interrupted." if isinstance(exc, asyncio.CancelledError) else
                                "The AI request failed. Check the backend logs and retry.")
                db.commit()
        if not isinstance(exc, (HTTPException, asyncio.CancelledError, RequestCancelled)):
            import logging
            logging.getLogger(__name__).exception("Web AI task failed")
        if isinstance(exc, asyncio.CancelledError):
            raise
    finally:
        progress_sink.reset(context_token)
        cancel_signal.reset(cancel_token)
        _cancellations.pop(task_id, None)
        _cancel_waiters.pop(task_id, None)
        with _progress_lock:
            _progress.pop(task_id, None)
        for file in files:
            await file.close()
        for item in stored:
            item.target.unlink(missing_ok=True)
        _capacity.release()


async def _submit(kind, slug, payload, files, user, db):
    if kind == "assistant" and payload.get("conversation_id"):
        assistant.require_conversation(payload["conversation_id"], payload["course_id"], user, db)
    if kind == "assistant" and payload.get("retry_message_id"):
        assistant.retry_quiz(payload["retry_message_id"], payload["course_id"], payload.get("conversation_id"), user, db)
    _check(kind, slug, payload.get("course_id"), payload.get("prompt", ""), user, db)
    if len(files) > settings.max_tool_attachments:
        raise HTTPException(422, "Too many attachments")
    if not _capacity.acquire(blocking=False):
        raise HTTPException(429, "The backend is busy. Please try again shortly.")
    stored = []
    try:
        for file in files:
            stored.append(await store_upload(file, allowed_extensions=SUPPORTED_DOCUMENTS,
                subdirectory="web_pending", unsupported_detail="Upload PDF, PPTX, DOCX or TXT documents."))
        task_id = uuid.uuid4().hex
        db.add(WebTask(id=task_id, user_id=user.id))
        db.commit()
        _cancellations[task_id] = Event()
        _cancel_waiters[task_id] = asyncio.Event()
        task = asyncio.create_task(_execute(task_id, user.id, kind, slug, payload, stored))
        _running.add(task)
        task.add_done_callback(_running.discard)
        return {"task_id": task_id, "status": "queued"}
    except BaseException:
        for item in stored:
            item.target.unlink(missing_ok=True)
        _capacity.release()
        raise
    finally:
        for file in files:
            await file.close()


@router.post("/assistant", status_code=202)
async def submit_assistant(payload: assistant.ChatRequest, user: CurrentUser, db: DB):
    return await _submit("assistant", None, payload.model_dump(), [], user, db)


@router.post("/assistant-with-attachments", status_code=202)
async def submit_assistant_files(user: CurrentUser, db: DB, course_id: int = Form(...),
                                 prompt: str = Form(...), files: list[UploadFile] = File(...), conversation_id: str | None = Form(None)):
    payload = assistant.ChatRequest(course_id=course_id, prompt=prompt, conversation_id=conversation_id)
    return await _submit("assistant", None, payload.model_dump(), files, user, db)


@router.post("/tools/{slug}", status_code=202)
async def submit_tool(slug: str, payload: ToolRunRequest, user: CurrentUser, db: DB):
    return await _submit("tool", slug, payload.model_dump(), [], user, db)


@router.post("/tools/{slug}/attachments", status_code=202)
async def submit_tool_files(slug: str, user: CurrentUser, db: DB, course_id: int = Form(...),
                            input: str = Form("{}"), files: list[UploadFile] = File(...),
                            require_model_output: bool = Form(False)):
    import json
    try:
        payload = ToolRunRequest(course_id=course_id, input=json.loads(input), require_model_output=require_model_output)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, "Tool input must be a valid JSON object") from exc
    return await _submit("tool", slug, payload.model_dump(), files, user, db)


@router.get("/{task_id}")
def task_status(task_id: str, user: CurrentUser, db: DB):
    record = db.scalar(select(WebTask).where(WebTask.id == task_id, WebTask.user_id == user.id))
    if not record:
        raise HTTPException(404, "Request not found")
    with _progress_lock:
        progress = deepcopy(_progress.get(task_id))
    if progress:
        progress["elapsed_seconds"] = round(time.monotonic() - progress.pop("started"), 1)
    return {"task_id": record.id, "status": record.status, "result": record.output if record.status == "completed" else None,
            "error": record.error, "progress": progress}


@router.post("/{task_id}/cancel")
async def cancel_task(task_id: str, user: CurrentUser, db: DB):
    record = db.scalar(select(WebTask).where(WebTask.id == task_id, WebTask.user_id == user.id))
    if not record:
        raise HTTPException(404, "Request not found")
    if record.status in {"queued", "running", "cancelling"}:
        signal = _cancellations.get(task_id)
        if signal:
            signal.set()
            _cancel_waiters[task_id].set()
            record.status = "cancelling"
            db.commit()
    return {"task_id": task_id, "status": record.status,
            "detail": "Cancellation requested. An active GPU call may finish before work stops; no new reply will be saved after cancellation is observed."}
