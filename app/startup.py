"""Small shared state for desktop AI preparation (web deployments default ready)."""
from threading import Lock

_lock = Lock()
_state = {"loading": False, "stage": "", "error": None}


def update_startup(*, loading: bool, stage: str = "", error: str | None = None) -> None:
    with _lock:
        _state.update(loading=loading, stage=stage, error=error)


def startup_status() -> dict:
    with _lock:
        return dict(_state)
