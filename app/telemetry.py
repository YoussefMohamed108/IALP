from __future__ import annotations

from collections import Counter
import re
from threading import Lock


class HttpMetrics:
    def __init__(self) -> None:
        self._requests: Counter[tuple[str, str, int]] = Counter()
        self._duration_sum = 0.0
        self._duration_count = 0
        self._lock = Lock()

    def observe(self, method: str, path: str, status_code: int, duration: float) -> None:
        if status_code == 404 and path.startswith("/api/"):
            route = "/api/{unknown}"
        else:
            route = path if path.startswith("/api/") or path == "/metrics" else "/frontend"
        route = re.sub(r"/[0-9]+(?=/|$)", "/{id}", route)
        route = re.sub(r"/[0-9a-fA-F-]{16,}(?=/|$)", "/{id}", route)
        with self._lock:
            self._requests[(method, route, status_code)] += 1
            self._duration_sum += duration
            self._duration_count += 1

    def render(self) -> str:
        with self._lock:
            request_lines = [
                f'ialp_http_requests_total{{method="{method}",path="{path}",status="{code}"}} {count}'
                for (method, path, code), count in sorted(self._requests.items())
            ]
            duration_sum = self._duration_sum
            duration_count = self._duration_count
        return "\n".join(
            [
                "# HELP ialp_http_requests_total Total HTTP requests.",
                "# TYPE ialp_http_requests_total counter",
                *request_lines,
                "# HELP ialp_http_request_duration_seconds HTTP request duration.",
                "# TYPE ialp_http_request_duration_seconds summary",
                f"ialp_http_request_duration_seconds_sum {duration_sum:.6f}",
                f"ialp_http_request_duration_seconds_count {duration_count}",
                "",
            ]
        )


http_metrics = HttpMetrics()
