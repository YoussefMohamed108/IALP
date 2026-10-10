from __future__ import annotations

import json
import os


_client = None


async def client():
    global _client
    url = os.getenv("IALP_REDIS_URL")
    if not url:
        return None
    if _client is None:
        try:
            from redis.asyncio import from_url

            _client = from_url(url, encoding="utf-8", decode_responses=True, socket_connect_timeout=1)
            await _client.ping()
        except Exception:
            _client = None
    return _client


async def get_json(key: str):
    target = await client()
    if target is None:
        return None
    try:
        value = await target.get(key)
        return json.loads(value) if value else None
    except Exception:
        return None


async def set_json(key: str, value, ttl_seconds: int = 300) -> None:
    target = await client()
    if target is not None:
        try:
            await target.set(key, json.dumps(value, separators=(",", ":")), ex=ttl_seconds)
        except Exception:
            pass


async def invalidate_course(course_id: int) -> None:
    target = await client()
    if target is None:
        return
    try:
        async for key in target.scan_iter(match=f"ialp:rag:{course_id}:*"):
            await target.delete(key)
    except Exception:
        pass


async def close_cache() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
    _client = None
