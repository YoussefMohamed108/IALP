from __future__ import annotations

import re

from fastapi import APIRouter, Query
from sqlalchemy import select

from ..access import require_course_access
from ..dependencies import CurrentUser, DB
from ..models import ContentChunk, ContentDocument


router = APIRouter(prefix="/api/knowledge", tags=["course-knowledge"])


@router.get("/search")
def search_course_knowledge(
    course_id: int,
    user: CurrentUser,
    db: DB,
    q: str = Query(min_length=2, max_length=200),
    limit: int = Query(default=5, ge=1, le=20),
):
    require_course_access(course_id, user, db)
    terms = {term.lower() for term in re.findall(r"[\w-]+", q) if len(term) > 1}
    rows = db.execute(
        select(ContentChunk, ContentDocument)
        .join(ContentDocument, ContentDocument.id == ContentChunk.document_id)
        .where(
            ContentChunk.course_id == course_id,
            ContentDocument.is_visible.is_(True),
            ContentDocument.status == "ready",
        )
        .limit(500)
    ).all()
    ranked = []
    for chunk, document in rows:
        lowered = chunk.text.lower()
        score = sum(lowered.count(term) for term in terms)
        if score:
            ranked.append((score, chunk, document))
    ranked.sort(key=lambda item: (-item[0], item[1].ordinal))
    return {
        "query": q,
        "items": [
            {
                "chunk_id": chunk.id,
                "document_id": document.id,
                "document_name": document.original_name,
                "ordinal": chunk.ordinal,
                "text": chunk.text,
                "score": score,
            }
            for score, chunk, document in ranked[:limit]
        ],
    }
