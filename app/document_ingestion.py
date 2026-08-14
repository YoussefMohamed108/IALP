from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from docx import Document
from fastapi import HTTPException, UploadFile, status
from pptx import Presentation

from .config import settings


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

    def model_context(self) -> dict:
        return {
            "name": self.original_name,
            "mime_type": self.mime_type,
            "text": self.text,
            "section_count": self.section_count,
            "image_count": self.image_count,
            "checksum_sha256": self.checksum_sha256,
        }


def _safe_name(filename: str | None) -> str:
    name = Path(filename or "attachment").name
    name = "".join(character for character in name if character.isprintable() and character not in "\r\n")
    return name[:255] or "attachment"


def _clean_text(parts: list[str]) -> str:
    text = "\n\n".join(part.strip() for part in parts if part and part.strip())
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
                if notes:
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


def extract_document(path: Path, extension: str) -> tuple[str, int, int]:
    extractors = {".pdf": _extract_pdf, ".pptx": _extract_pptx, ".docx": _extract_docx, ".txt": _extract_txt}
    return extractors[extension](path)


async def ingest_upload(file: UploadFile) -> IngestedDocument:
    original_name = _safe_name(file.filename)
    extension = Path(original_name).suffix.lower()
    if extension not in SUPPORTED_DOCUMENTS:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "AI attachments support PDF, PPTX, and DOCX files")

    attachment_dir = settings.storage_dir / "ai_attachments"
    attachment_dir.mkdir(parents=True, exist_ok=True)
    storage_key = f"ai_attachments/{uuid.uuid4().hex}{extension}"
    target = settings.storage_dir / storage_key
    temporary = target.with_suffix(target.suffix + ".part")
    digest = hashlib.sha256()
    size = 0
    try:
        with temporary.open("xb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_mb * 1024 * 1024:
                    raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Maximum attachment size is {settings.max_upload_mb} MB")
                digest.update(chunk)
                output.write(chunk)
        temporary.replace(target)
        try:
            text, section_count, image_count = extract_document(target, extension)
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{original_name} could not be read as a valid {extension[1:].upper()} file") from error
        if not text:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{original_name} contains no extractable text; scanned files require Tesseract OCR")
        return IngestedDocument(original_name, storage_key, SUPPORTED_DOCUMENTS[extension], size, digest.hexdigest(), text, section_count, image_count)
    except Exception:
        temporary.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        raise


def remove_ingested_files(documents: list[IngestedDocument]) -> None:
    for document in documents:
        (settings.storage_dir / document.storage_key).unlink(missing_ok=True)
