from __future__ import annotations

from threading import Lock


class ServiceMetrics:
    def __init__(self, module: str) -> None:
        self.module = module
        self._requests = 0
        self._duration = 0.0
        self._lock = Lock()

    def record(self, duration_seconds: float) -> None:
        with self._lock:
            self._requests += 1
            self._duration += duration_seconds

    def render(self) -> str:
        with self._lock:
            count = self._requests
            duration = self._duration
        return "\n".join(
            [
                "# HELP ialp_model_requests_total Total model prediction requests.",
                "# TYPE ialp_model_requests_total counter",
                f'ialp_model_requests_total{{module="{self.module}"}} {count}',
                "# HELP ialp_model_request_duration_seconds Model prediction duration.",
                "# TYPE ialp_model_request_duration_seconds summary",
                f'ialp_model_request_duration_seconds_sum{{module="{self.module}"}} {duration:.6f}',
                f'ialp_model_request_duration_seconds_count{{module="{self.module}"}} {count}',
                "",
            ]
        )
