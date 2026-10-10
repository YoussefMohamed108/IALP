from __future__ import annotations

import re

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select

from ..access import require_course_access
from ..dependencies import CurrentUser, DB
from ..models import ContentChunk, ContentDocument
from ..knowledge_gateway import semantic_course_search


router = APIRouter(prefix="/api/knowledge", tags=["course-knowledge"])


@router.get("/search")
async def search_course_knowledge(
    course_id: int,
    user: CurrentUser,
    db: DB,
    q: str = Query(min_length=2, max_length=200),
    limit: int = Query(default=5, ge=1, le=20),
):
    require_course_access(course_id, user, db)
    semantic = await semantic_course_search(course_id, q, limit)
    if semantic:
        return {"query": q, "retrieval": "semantic", "items": semantic}
    terms = {term.lower() for term in re.findall(r"[\w-]+", q) if len(term) > 1}
    query = (
        select(ContentChunk, ContentDocument)
        .join(ContentDocument, ContentDocument.id == ContentChunk.document_id)
        .where(
            ContentChunk.course_id == course_id,
            ContentDocument.is_visible.is_(True),
            ContentDocument.status == "ready",
        )
    )
    if terms:
        query = query.where(or_(*(func.lower(ContentChunk.text).contains(term, autoescape=True) for term in terms)))
    rows = db.execute(query.limit(500)).all()
    ranked = []
    for chunk, document in rows:
        lowered = chunk.text.lower()
        score = sum(lowered.count(term) for term in terms)
        if score:
            ranked.append((score, chunk, document))
    ranked.sort(key=lambda item: (-item[0], item[1].ordinal))
    return {
        "query": q,
        "retrieval": "lexical-fallback",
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
