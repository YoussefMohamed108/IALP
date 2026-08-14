from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException, status


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def record(self, key: str, limit: int, window_seconds: int) -> int | None:
        now = monotonic()
        with self._lock:
            events = self._events[key]
            while events and events[0] <= now - window_seconds:
                events.popleft()
            events.append(now)
            if len(events) <= limit:
                return None
            return max(1, int(window_seconds - (now - events[0])))

    def clear(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)


limiter = SlidingWindowLimiter()


def reject_if_limited(key: str, limit: int, window_seconds: int) -> None:
    retry_after = limiter.record(key, limit, window_seconds)
    if retry_after is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many requests. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
