from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException, status


class SlidingWindowLimiter:
    def __init__(self, max_keys: int = 10_000) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._expires: dict[str, float] = {}
        self._operations = 0
        self._max_keys = max_keys
        self._lock = Lock()

    def _purge(self, now: float) -> None:
        expired = [key for key, expiry in self._expires.items() if expiry <= now]
        for key in expired:
            self._events.pop(key, None)
            self._expires.pop(key, None)
        if len(self._events) > self._max_keys:
            overflow = len(self._events) - self._max_keys
            for key, _expiry in sorted(self._expires.items(), key=lambda item: item[1])[:overflow]:
                self._events.pop(key, None)
                self._expires.pop(key, None)

    def record(self, key: str, limit: int, window_seconds: int) -> int | None:
        now = monotonic()
        with self._lock:
            self._operations += 1
            if self._operations % 256 == 0 or len(self._events) >= self._max_keys:
                self._purge(now)
            events = self._events[key]
            while events and events[0] <= now - window_seconds:
                events.popleft()
            events.append(now)
            self._expires[key] = now + window_seconds
            if len(events) <= limit:
                return None
            return max(1, int(window_seconds - (now - events[0])))

    def clear(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)
            self._expires.pop(key, None)


limiter = SlidingWindowLimiter()


def reject_if_limited(key: str, limit: int, window_seconds: int) -> None:
    retry_after = limiter.record(key, limit, window_seconds)
    if retry_after is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many requests. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
