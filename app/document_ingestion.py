from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

import pymupdf
from docx import Document
from fastapi import HTTPException, UploadFile, status
from pptx import Presentation
from starlette.concurrency import run_in_threadpool

from .config import settings
from .cloud_storage import persist_upload, discard_upload
from .attachment_policy import temporary_evidence, retain_ai_attachments
from .vision_gateway import VISION_PROMPT_VERSION, VisualEvidence, VisionResult, analyze_document_images

EXTRACTION_VERSION = "native-vision-v2"
_extraction_locks = tuple(threading.Lock() for _ in range(64))


SUPPORTED_DOCUMENTS = {
    ".pdf": "application/pdf",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
}


@dataclass(frozen=True)
class IngestedDocument:
    original_name: str
    storage_key: str
    mime_type: str
    size_bytes: int
    checksum_sha256: str
    text: str
    section_count: int
    image_count: int
    visual_status: str = "not_needed"
    visual_detail: str = ""

    def model_context(self) -> dict:
        return {
            "name": self.original_name,
            "mime_type": self.mime_type,
            "text": self.text,
            "section_count": self.section_count,
            "image_count": self.image_count,
            "checksum_sha256": self.checksum_sha256,
            "visual_status": self.visual_status,
            "visual_detail": self.visual_detail,
        }


@dataclass(frozen=True)
class StoredUpload:
    original_name: str
    extension: str
    storage_key: str
    target: Path
    size_bytes: int
    checksum_sha256: str


def safe_filename(filename: str | None) -> str:
    name = Path(filename or "attachment").name
    name = "".join(character for character in name if character.isprintable() and character not in "\r\n")
    return name[:255] or "attachment"


async def store_upload(
    file: UploadFile,
    *,
    allowed_extensions: set[str] | dict[str, str],
    subdirectory: str = "",
    unsupported_detail: str,
) -> StoredUpload:
    """Stream an upload once, enforcing size and safe-name constraints centrally."""
    original_name = safe_filename(file.filename)
    extension = Path(original_name).suffix.lower()
    if extension not in allowed_extensions:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, unsupported_detail)
    filename = f"{uuid.uuid4().hex}{extension}"
    storage_key = (Path(subdirectory) / filename).as_posix() if subdirectory else filename
    target = settings.storage_dir / storage_key
    target.parent.mkdir(parents=True, exist_ok=True)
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
        # Pending queue files are deliberately transient. Committed lecture and
        # chat files are saved remotely before the database records their keys.
        if subdirectory != "web_pending" and not temporary_evidence.get():
            await run_in_threadpool(persist_upload, storage_key, target, SUPPORTED_DOCUMENTS.get(extension, "application/octet-stream"))
        return StoredUpload(original_name, extension, storage_key, target, size, digest.hexdigest())
    except Exception:
        temporary.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        raise


def _clean_text(parts: list[str]) -> str:
    text = "\n\n".join(part.strip() for part in parts if part and part.strip())
    text = text.replace("\ufffd", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[: settings.max_extracted_characters]


def _extract_pdf(path: Path) -> tuple[str, int, int]:
    parts: list[str] = []
    image_count = 0
    try:
        # Opening from bytes avoids a PyMuPDF/Windows handle leak when a corrupt
        # file fails during document construction.
        with pymupdf.open(stream=path.read_bytes(), filetype="pdf") as document:
            for page_number, page in enumerate(document, start=1):
                image_count += len(page.get_images(full=True))
                page_text = page.get_text("text").strip()
                if not page_text:
                    try:
                        text_page = page.get_textpage_ocr(language="eng", dpi=150, full=True)
                        page_text = page.get_text("text", textpage=text_page).strip()
                    except RuntimeError:
                        page_text = ""
                if page_text:
                    parts.append(f"[Page {page_number}]\n{page_text}")
            section_count = document.page_count
    except Exception as error:
        raise ValueError("PDF could not be read") from error
    return _clean_text(parts), section_count, image_count


def _shape_text(shape) -> list[str]:
    parts: list[str] = []
    if getattr(shape, "has_text_frame", False):
        value = shape.text.strip()
        if value:
            parts.append(value)
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    if hasattr(shape, "shapes"):
        for child in shape.shapes:
            parts.extend(_shape_text(child))
    return parts


def _extract_pptx(path: Path) -> tuple[str, int, int]:
    parts: list[str] = []
    image_count = 0
    try:
        presentation = Presentation(path)
        for slide_number, slide in enumerate(presentation.slides, start=1):
            slide_parts: list[str] = []
            for shape in slide.shapes:
                slide_parts.extend(_shape_text(shape))
                if getattr(shape, "shape_type", None) == 13:  # MSO_SHAPE_TYPE.PICTURE
                    image_count += 1
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes and not re.search(r"lecture slides prepared for|text book|ref book", notes, re.I):
                    slide_parts.append(f"Speaker notes: {notes}")
            if slide_parts:
                parts.append(f"[Slide {slide_number}]\n" + "\n".join(slide_parts))
        section_count = len(presentation.slides)
    except Exception as error:
        raise ValueError("PPTX could not be read") from error
    return _clean_text(parts), section_count, image_count


def _extract_docx(path: Path) -> tuple[str, int, int]:
    parts: list[str] = []
    try:
        document = Document(path)
        parts.extend(paragraph.text for paragraph in document.paragraphs)
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
        section_count = len(document.sections)
        image_count = len(document.inline_shapes)
    except Exception as error:
        raise ValueError("DOCX could not be read") from error
    return _clean_text(parts), section_count, image_count


def _extract_txt(path: Path) -> tuple[str, int, int]:
    try:
        return _clean_text([path.read_text(encoding="utf-8", errors="replace")]), 1, 0
    except OSError as error:
        raise ValueError("Text file could not be read") from error


def chunk_text(text: str, max_characters: int = 1400, overlap: int = 160) -> list[str]:
    """Split extracted lecture text into bounded, overlapping retrieval chunks."""
    normalized = text.strip()
    if not normalized:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(start + max_characters, len(normalized))
        if end < len(normalized):
            boundary = max(normalized.rfind("\n", start, end), normalized.rfind(". ", start, end))
            if boundary > start + max_characters // 2:
                end = boundary + 1
        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(normalized):
            break
        start = max(end - overlap, start + 1)
    return chunks


def classify_chunk(text: str) -> tuple[str, str]:
    """Create conservative topic/Bloom metadata until an LLM tagger is configured."""
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("[Page ") and not line.startswith("[Slide ")]
    first = re.sub(r"\s+", " ", lines[0] if lines else "Course concept")
    topic = first.split(".", 1)[0].split(":", 1)[0][:160].strip() or "Course concept"
    lowered = text.casefold()
    if any(token in lowered for token in ("apply", "calculate", "solve", "implement", "example", "scenario")):
        bloom = "apply"
    elif any(token in lowered for token in ("explain", "compare", "relationship", "why", "interpret")):
        bloom = "understand"
    else:
        bloom = "remember"
    return topic, bloom


def extract_document(path: Path, extension: str) -> tuple[str, int, int]:
    extractors = {".pdf": _extract_pdf, ".pptx": _extract_pptx, ".docx": _extract_docx, ".txt": _extract_txt}
    return extractors[extension](path)


def extract_document_with_vision(path: Path, extension: str) -> tuple[str, int, int, VisionResult]:
    """Reuse versioned, private extraction by content (not upload filename).

    Changes to file bytes, model, vision prompt/limits or extractor invalidate
    the cache. Failed/unavailable/timed-out enrichment is deliberately retried.
    """
    if temporary_evidence.get():
        text, sections, images = extract_document(path, extension)
        visual = analyze_document_images(path, extension)
        return _clean_text([text, visual.as_text()]) if visual.evidence else text, sections, images, visual
    digest = hashlib.sha256()
    with path.open("rb") as input_file:
        for block in iter(lambda: input_file.read(1024 * 1024), b""):
            digest.update(block)
    signature = {"version": EXTRACTION_VERSION, "extension": extension,
                 "vision_prompt": VISION_PROMPT_VERSION, "text_limit": settings.max_extracted_characters,
                 **{name: os.getenv(name, default) for name, default in (
                     ("IALP_VISION_MODEL", "qwen3-vl:4b"), ("IALP_VISION_PROVIDER", "ollama"),
                     ("IALP_VISION_MAX_IMAGES", "24"), ("IALP_OLLAMA_URL", "http://127.0.0.1:11434"),
                     ("IALP_VISION_DOCUMENT_TIMEOUT_SECONDS", "180"),
                     ("IALP_LLAMACPP_MODEL_NAME", ""))}}
    from .cloud_ai import gemini_configuration
    cloud = gemini_configuration()
    signature.update(selected_vision_provider=cloud.effective_vision_provider,
                     selected_local_vision_model=cloud.effective_local_vision_model)
    if cloud.effective_vision_provider == "gemini":
        signature.update(gemini_vision_model=cloud.vision_model, cloud_provider="gemini")
    digest.update(json.dumps(signature, sort_keys=True).encode())
    key = digest.hexdigest()
    cache = settings.storage_dir / "extraction_cache" / f"{key}.json"
    with _extraction_locks[int(key[:4], 16) % len(_extraction_locks)]:
        try:
            saved = json.loads(cache.read_text(encoding="utf-8"))
            visual_data = saved["visual"]
            visual = VisionResult(**{**visual_data, "evidence": tuple(VisualEvidence(**item) for item in visual_data["evidence"])})
            return saved["text"], saved["sections"], saved["images"], visual
        except (OSError, ValueError, KeyError, TypeError):
            pass
        text, sections, images = extract_document(path, extension)
        visual = analyze_document_images(path, extension)
        if visual.evidence:
            text = _clean_text([text, visual.as_text()])
        completed_selection = (visual.status == "partial" and not visual.failure_count
                               and visual.attempted_count >= min(int(signature["IALP_VISION_MAX_IMAGES"]), visual.candidate_count))
        if visual.status in {"complete", "not_needed"} or completed_selection:
            try:
                cache.parent.mkdir(parents=True, exist_ok=True)
                temporary = cache.with_suffix(f".{uuid.uuid4().hex}.tmp")
                temporary.write_text(json.dumps({"text": text, "sections": sections, "images": images, "visual": asdict(visual)}), encoding="utf-8")
                temporary.replace(cache)
            except OSError:
                # A cache write failure must not discard a valid extraction.
                pass
        return text, sections, images, visual


async def ingest_upload(file: UploadFile) -> IngestedDocument:
    token = temporary_evidence.set(not retain_ai_attachments())
    try:
        return await _ingest_upload(file)
    finally:
        temporary_evidence.reset(token)


async def _ingest_upload(file: UploadFile) -> IngestedDocument:
    stored = await store_upload(
        file,
        allowed_extensions=SUPPORTED_DOCUMENTS,
        subdirectory="ai_attachments",
        unsupported_detail="AI attachments support PDF, PPTX, and DOCX files",
    )
    try:
        try:
            text, section_count, image_count, visual = await run_in_threadpool(extract_document_with_vision, stored.target, stored.extension)
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{stored.original_name} could not be read as a valid {stored.extension[1:].upper()} file") from error
        if not text:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{stored.original_name} contains no extractable text; scanned files require Tesseract OCR")
        return IngestedDocument(stored.original_name, stored.storage_key, SUPPORTED_DOCUMENTS[stored.extension], stored.size_bytes, stored.checksum_sha256, text, section_count, image_count, visual.status, visual.detail)
    except Exception:
        if temporary_evidence.get():
            stored.target.unlink(missing_ok=True)
        else:
            await run_in_threadpool(discard_upload, stored.storage_key)
        raise


def remove_ingested_files(documents: list[IngestedDocument]) -> None:
    for document in documents:
        if not retain_ai_attachments():
            from .cloud_storage import upload_path
            upload_path(document.storage_key).unlink(missing_ok=True)
        else:
            discard_upload(document.storage_key)
