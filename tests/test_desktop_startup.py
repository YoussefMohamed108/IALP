import sys
import os
import threading
from types import SimpleNamespace

import desktop
import pytest


def test_window_opens_before_slow_ai_warmup_finishes(monkeypatch):
    previous_models = {name: os.environ.get(name) for name in ("IALP_LOCAL_TEXT_MODEL", "IALP_VISION_MODEL", "IALP_PERSONAL_MODE", "IALP_DEFAULT_TEXT_MODEL", "IALP_AUTO_GPU")}
    release = threading.Event()
    entered = threading.Event()
    finished = threading.Event()

    def slow_gpu(*args, **kwargs):
        entered.set()
        release.wait(0.8)
        finished.set()
        return None

    def open_window(*args, **kwargs):
        assert entered.wait(0.3)
        assert not finished.is_set(), "Window was blocked behind AI warm-up"
        release.set()

    monkeypatch.delenv("IALP_HEADLESS", raising=False)
    monkeypatch.setattr(desktop, "start_packaged_gpu_sidecar", slow_gpu)
    monkeypatch.setattr(desktop, "start_dropout_sidecar", lambda **kwargs: None)
    monkeypatch.setattr(desktop, "start_originality_sidecar", lambda **kwargs: None)
    monkeypatch.setattr(desktop, "start_remaining_sidecars", lambda **kwargs: [])
    monkeypatch.setattr(desktop, "serve", lambda: None)
    monkeypatch.setattr(desktop, "wait_until_ready", lambda: None)
    monkeypatch.setitem(sys.modules, "webview", SimpleNamespace(create_window=open_window, start=lambda **kwargs: None))
    try:
        desktop.main()
    finally:
        release.set()
        for name, value in previous_models.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def test_background_shutdown_stops_owned_process_during_warmup():
    assert hasattr(desktop, "BackgroundServices"), "Startup needs ownership before warm-up completes"
    manager = desktop.BackgroundServices()
    calls = []
    process = SimpleNamespace(poll=lambda: None, terminate=lambda: calls.append("terminate"), wait=lambda **kwargs: None)
    manager.track(process)
    manager.close()
    assert calls == ["terminate"]
    late = SimpleNamespace(poll=lambda: None, terminate=lambda: calls.append("late"), wait=lambda **kwargs: None)
    manager.track(late)
    assert calls == ["terminate", "late"]


def test_ai_requests_get_retry_message_while_portal_is_preparing():
    from fastapi import HTTPException
    from app.models import Role
    from app.routers.tools import validate_tool_access
    from app.startup import update_startup

    update_startup(loading=True, stage="Loading language model")
    try:
        with pytest.raises(HTTPException) as error:
            validate_tool_access("quiz-generator", SimpleNamespace(role=Role.STUDENT), None)
        assert error.value.status_code == 503
        assert "still preparing" in error.value.detail
    finally:
        update_startup(loading=False)


def test_startup_status_endpoint_reports_preparation_without_login():
    from fastapi.testclient import TestClient
    from app.main import app
    from app.startup import update_startup

    update_startup(loading=True, stage="Loading language model")
    try:
        response = TestClient(app).get("/api/startup")
        assert response.status_code == 200
        assert response.json()["loading"] is True
        assert response.json()["stage"] == "Loading language model"
    finally:
        update_startup(loading=False)
