"""Hosted website split: Vercel light API + AI backend on the owner's PC."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import re
import sys
import tempfile

_test_directory = tempfile.TemporaryDirectory(prefix="split-tests-", dir=Path(__file__).resolve().parents[1] / "tmp")
if "app.database" not in sys.modules:
    os.environ["IALP_DATABASE_URL"] = f"sqlite:///{(Path(_test_directory.name) / 'test.db').as_posix()}"
    os.environ["IALP_STORAGE_DIR"] = str(Path(_test_directory.name) / "uploads")

from fastapi.testclient import TestClient

from app import ai_backend, cloud_storage
from app.database import Base, SessionLocal, engine
from app.deployment_role import AI_ROUTES, is_ai_route
from app.main import create_app
from app.models import AIBackendStatus
from scripts.build_web_frontend import build_split

ROOT = Path(__file__).resolve().parents[1]


def _app(monkeypatch, role, **env):
    monkeypatch.setenv("IALP_DEPLOYMENT_ROLE", role)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    Base.metadata.create_all(engine)
    return TestClient(create_app())


def _clear_status():
    with SessionLocal() as db:
        db.query(AIBackendStatus).delete()
        db.commit()


def test_ai_route_classification():
    assert is_ai_route("POST", "/api/assistant/messages")
    assert is_ai_route("POST", "/api/web/tasks/assistant-with-attachments")
    assert is_ai_route("GET", "/api/web/tasks/abc123")
    assert is_ai_route("POST", "/api/tools/quiz-generator/run-with-attachments")
    assert is_ai_route("PUT", "/api/llm/cloud-settings")
    assert is_ai_route("POST", "/api/courses/7/materials")
    assert is_ai_route("POST", "/api/advisors/students/3/risk-assessments")
    # Light routes stay on the website, including history and downloads.
    assert not is_ai_route("GET", "/api/assistant/messages")
    assert not is_ai_route("GET", "/api/courses/7/materials")
    assert not is_ai_route("GET", "/api/courses/7/materials/2/download")
    assert not is_ai_route("POST", "/api/auth/login")
    assert not is_ai_route("GET", "/api/tools")
    assert not is_ai_route("OPTIONS", "/api/llm/settings")


def test_browser_and_server_route_lists_match():
    script = (ROOT / "app/static/backend-routing.js").read_text(encoding="utf-8")
    browser = [(method, pattern.replace("\\/", "/")) for method, pattern in re.findall(r'\["([A-Z*]+)", /\^(.*?)\$/\]', script)]
    server = list(AI_ROUTES)
    assert browser == server


def test_light_api_refuses_ai_routes_and_hides_pc_only_routers(monkeypatch):
    client = _app(monkeypatch, "light")
    response = client.post("/api/assistant/messages", json={})
    assert response.status_code == 503 and "PC" in response.json()["detail"]
    assert client.get("/api/llm/settings").status_code == 503
    assert client.get("/api/campus/status").status_code == 404
    health = client.get("/api/health").json()
    assert health["role"] == "light" and "services" not in health


def test_light_api_reports_pc_address_only_while_fresh(monkeypatch):
    client = _app(monkeypatch, "light")
    _clear_status()
    assert client.get("/api/ai-backend").json() == {**client.get("/api/ai-backend").json(), "online": False, "url": "", "split": True}
    ai_backend.publish("https://quiet-river-1234.trycloudflare.com", ready=True, stage="Ready")
    data = client.get("/api/ai-backend").json()
    assert data["online"] and data["ready"] and data["url"] == "https://quiet-river-1234.trycloudflare.com"
    with SessionLocal() as db:
        db.get(AIBackendStatus, 1).updated_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
    data = client.get("/api/ai-backend").json()
    assert not data["online"] and data["url"] == ""
    ai_backend.publish("http://insecure.example.com", ready=True)
    assert client.get("/api/ai-backend").json()["url"] == ""
    _clear_status()


def test_full_desktop_mode_keeps_one_origin(monkeypatch):
    client = _app(monkeypatch, "full")
    assert client.get("/api/ai-backend").json()["split"] is False
    assert client.get("/static/backend-routing.js").status_code == 200


def test_pc_backend_allows_only_the_website_origin(monkeypatch):
    client = _app(monkeypatch, "ai", IALP_ALLOWED_ORIGINS="https://ialp.example.vercel.app, not-a-url")
    headers = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    allowed = client.options("/api/web/tasks/assistant", headers={**headers, "Origin": "https://ialp.example.vercel.app"})
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "https://ialp.example.vercel.app"
    denied = client.options("/api/web/tasks/assistant", headers={**headers, "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in denied.headers


def test_tunnel_address_comes_from_fixed_url_or_latest_quick_tunnel(tmp_path, monkeypatch):
    log = tmp_path / "tunnel.err.log"
    log.write_text("INF |  https://old-name-aaaa.trycloudflare.com  |\nINF |  https://new-name-bbbb.trycloudflare.com  |\n")
    monkeypatch.delenv("IALP_AI_PUBLIC_URL", raising=False)
    monkeypatch.setenv("IALP_TUNNEL_LOG", str(log))
    assert ai_backend.current_public_url() == "https://new-name-bbbb.trycloudflare.com"
    monkeypatch.setenv("IALP_AI_PUBLIC_URL", "https://ai.example.com/")
    assert ai_backend.current_public_url() == "https://ai.example.com"
    monkeypatch.setenv("IALP_AI_PUBLIC_URL", "https://user:pass@ai.example.com")
    assert ai_backend.current_public_url() == "https://new-name-bbbb.trycloudflare.com"


def test_signed_download_link_is_short_lived_and_named(monkeypatch):
    calls = []

    class FakeResponse:
        status_code = 200
        def json(self):
            return {"signedURL": "/object/sign/ialp-files/materials/a.pdf?token=t"}

    class FakeClient:
        def __init__(self, **_): pass
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def post(self, url, headers, json):
            calls.append((url, json))
            return FakeResponse()

    monkeypatch.setenv("SUPABASE_URL", "https://abcdefgh.supabase.co")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_fixture")
    monkeypatch.setattr(cloud_storage.httpx, "Client", FakeClient)
    url = cloud_storage.signed_download_url("materials/a.pdf", "Lecture 1.pdf")
    assert calls == [("https://abcdefgh.supabase.co/storage/v1/object/sign/ialp-files/materials/a.pdf", {"expiresIn": 120})]
    assert url == "https://abcdefgh.supabase.co/storage/v1/object/sign/ialp-files/materials/a.pdf?token=t&download=Lecture%201.pdf"


def test_split_bundle_is_static_and_flags_split_mode(tmp_path):
    build_split(tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert html.index("web-runtime.js") < html.index("backend-routing.js") < html.index("api-client.js")
    assert "IALP_SPLIT = true" in (tmp_path / "static/web-runtime.js").read_text()
    assert "Admin123!" not in (tmp_path / "static/app.js").read_text(encoding="utf-8")
    assert not (tmp_path / "vercel.json").exists() and not list(tmp_path.rglob("*.db"))


def test_vercel_config_routes_api_to_light_function_and_allows_tunnels():
    import json
    config = json.loads((ROOT / "vercel.json").read_text())
    assert config["rewrites"] == [{"source": "/api/:path*", "destination": "/api/index"}]
    assert "--split" in config["buildCommand"]
    csp = next(h["value"] for rule in config["headers"] for h in rule["headers"] if h["key"] == "Content-Security-Policy")
    assert "https://*.trycloudflare.com" in csp and "https://*.supabase.co" in csp
    entry = (ROOT / "api/index.py").read_text()
    assert 'os.environ["IALP_DEPLOYMENT_ROLE"] = "light"' in entry


def test_pc_backend_settings_validation():
    from scripts.pc_ai_backend import read_env_file, validate
    import pytest
    base = {"IALP_DATABASE_URL": "postgresql+psycopg://u:p@h:6543/postgres?sslmode=require",
            "SUPABASE_URL": "https://x.supabase.co", "IALP_ALLOWED_ORIGINS": "https://site.example"}
    validate(base)  # Storage key optional: files fail clearly until it is added.
    with pytest.raises(SystemExit):
        validate({**base, "SUPABASE_SECRET_KEY": "eyJ-legacy"})
    with pytest.raises(SystemExit):
        validate({**base, "IALP_DATABASE_URL": "postgresql+psycopg://u:p@h/postgres"})
    with pytest.raises(SystemExit):
        validate({k: v for k, v in base.items() if k != "IALP_ALLOWED_ORIGINS"})
    assert read_env_file(Path("/nonexistent")) == {}


def test_pc_text_engine_choice(monkeypatch):
    from scripts import pc_ai_backend
    assert pc_ai_backend.text_engine({"IALP_TEXT_ENGINE": "ollama"}) == "ollama"
    assert pc_ai_backend.text_engine({"IALP_TEXT_ENGINE": "builtin"}) == "builtin"
    expected = "builtin" if (ROOT / "data/models/Qwen3-4B/config.json").is_file() else "ollama"
    assert pc_ai_backend.text_engine({}) == expected


def test_builtin_qwen_start_restores_service_mode(monkeypatch):
    import desktop
    from scripts import pc_ai_backend
    seen = {}
    monkeypatch.setattr(desktop, "discover_gpu_runtime", lambda root: object())
    monkeypatch.setattr(desktop, "start_packaged_gpu_sidecar",
                        lambda on_spawn=None: seen.setdefault("mode", os.environ.get("IALP_MODEL_MODE")) or "started")
    monkeypatch.setattr(desktop, "_set_model_mode", lambda mode: os.environ.__setitem__("IALP_MODEL_MODE", mode))
    monkeypatch.setenv("IALP_MODEL_MODE", "service")
    monkeypatch.delenv("IALP_PRELOAD_LLM", raising=False)
    monkeypatch.delenv("IALP_AUTO_GPU", raising=False)
    pc_ai_backend.start_builtin_qwen()
    assert seen["mode"] is None and os.environ["IALP_MODEL_MODE"] == "service"
    assert os.environ["IALP_AUTO_GPU"] == "1" and os.environ["IALP_PRELOAD_LLM"] == "1"
