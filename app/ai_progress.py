"""Request-scoped progress; only validated tool outputs may be published."""
from contextvars import ContextVar

progress_sink = ContextVar("ialp_progress_sink", default=None)
cancel_signal = ContextVar("ialp_cancel_signal", default=None)


class RequestCancelled(Exception):
    """Cooperative cancellation; an in-flight GPU call may finish first."""


def check_cancelled():
    signal = cancel_signal.get()
    if signal is not None and signal.is_set():
        raise RequestCancelled("Cancelled by you. No new answer was saved.")


def publish_progress(stage, **event):
    check_cancelled()
    sink = progress_sink.get()
    if sink:
        sink({"stage": stage, **event})
