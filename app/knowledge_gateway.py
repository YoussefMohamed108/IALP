from __future__ import annotations

import os
import hashlib

import httpx

from .model_gateway import get_service_client
from .cache import get_json, invalidate_course, set_json


def knowledge_service_url() -> str | None:
    return os.getenv("KNOWLEDGE_SERVICE_URL")


async def index_course_chunks(course_id: int, chunks: list[dict]) -> bool:
    service_url = knowledge_service_url()
    if not service_url or not chunks:
        return False
    try:
        response = await get_service_client().post(f"{service_url.rstrip('/')}/ingest", json={"course_id": course_id, "chunks": chunks})
        response.raise_for_status()
        ready = response.json().get("status") == "ready"
        if ready:
            await invalidate_course(course_id)
        return ready
    except (httpx.HTTPError, ValueError):
        return False


async def semantic_course_search(course_id: int, query: str, limit: int = 8) -> list[dict]:
    service_url = knowledge_service_url()
    if not service_url or len(query.strip()) < 2:
        return []
    cache_key = f"ialp:rag:{course_id}:{limit}:{hashlib.sha256(query.strip().casefold().encode()).hexdigest()}"
    cached = await get_json(cache_key)
    if isinstance(cached, list):
        return cached
    try:
        response = await get_service_client().post(f"{service_url.rstrip('/')}/search", json={"course_id": course_id, "query": query, "limit": limit})
        response.raise_for_status()
        items = list(response.json().get("items") or [])
        await set_json(cache_key, items)
        return items
    except (httpx.HTTPError, ValueError):
        return []
