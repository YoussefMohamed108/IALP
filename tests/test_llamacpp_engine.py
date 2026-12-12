"""PC backend running one GGUF (Qwen3-VL) through llama.cpp's llama-server."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

import pytest

from ai_services import llamacpp_backend
from ai_services.llamacpp_backend import LlamaCppBackend, LlamaCppVisionProvider
from scripts import pc_ai_backend


class FakeLlamaServer(BaseHTTPRequestHandler):
    requests: list = []
    vision = True
    reply = '{"answer": "ok"}'

    def log_message(self, *args):
        pass

    def _send(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send({"status": "ok"})
        elif self.path == "/props":
            self._send({"modalities": {"vision": type(self).vision}})
        else:
            self._send({}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).requests.append((self.path, body))
        self._send({"choices": [{"finish_reason": "stop", "message": {"content": type(self).reply}}]})


@pytest.fixture
def server(monkeypatch):
    FakeLlamaServer.requests = []
    FakeLlamaServer.vision = True
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), FakeLlamaServer)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("IALP_LLAMACPP_URL", f"http://127.0.0.1:{httpd.server_address[1]}")
    monkeypatch.setenv("IALP_LLAMACPP_MODEL_NAME", "qwen3-vl-8b")
    yield FakeLlamaServer
    httpd.shutdown()


def test_text_backend_uses_openai_chat_with_schema(server):
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}}
    result = LlamaCppBackend().generate_json(system_prompt="s", user_prompt="u", response_schema=schema)
    assert result == {"answer": "ok"}
    path, body = server.requests[-1]
    assert path == "/v1/chat/completions"
    assert body["model"] == "qwen3-vl-8b" and body["temperature"] == 0
    assert body["response_format"]["json_schema"]["schema"] == schema
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


def test_vision_provider_sends_image_and_parses_evidence(server):
    server.reply = json.dumps({"contains_academic_content": True, "visible_text": "Gradient descent",
                               "description": "An arrow points downhill."})
    provider = LlamaCppVisionProvider()
    assert provider.ready() == (True, "")
    evidence = provider.describe(b"\x89PNG", source_ref="Slide 1", nearby_text="optimisation")
    assert evidence.visible_text == "Gradient descent" and evidence.description
    content = server.requests[-1][1]["messages"][0]["content"]
    assert content[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "Slide 1" in content[1]["text"]


def test_vision_needs_mmproj(server):
    server.vision = False
    ready, detail = LlamaCppVisionProvider().ready()
    assert not ready and "mmproj" in detail


def test_preference_and_gateway_route_to_llamacpp(server):
    from app.llm_preferences import get_llm_preference
    from app.models import Role

    class User:
        id, role, email = 5, Role.STUDENT, "s@example.com"

    preference = get_llm_preference(User(), None)
    assert preference["provider"] == "ollama" and preference["model"] == "qwen3-vl-8b"
    assert llamacpp_backend.llamacpp_enabled()


def test_disabled_without_url(monkeypatch):
    monkeypatch.delenv("IALP_LLAMACPP_URL", raising=False)
    assert not llamacpp_backend.llamacpp_enabled()


def test_pc_engine_defaults_and_command(tmp_path):
    server_exe, model, mmproj = (tmp_path / name for name in ("llama-server.exe", "m.gguf", "mmproj.gguf"))
    for path in (server_exe, model, mmproj):
        path.write_bytes(b"x")
    env = {"IALP_LLAMA_SERVER": str(server_exe), "IALP_GGUF_MODEL": str(model), "IALP_GGUF_MMPROJ": str(mmproj)}
    assert pc_ai_backend.text_engine(env) == "llamacpp"
    command = pc_ai_backend.llamacpp_command(env)
    assert command[:3] == [str(server_exe), "-m", str(model)]
    assert command[command.index("--mmproj") + 1] == str(mmproj)
    assert {"--jinja", "--fit", "--alias"} <= set(command)
    assert command[command.index("--device") + 1] == "Vulkan0"
    assert pc_ai_backend.text_engine({**env, "IALP_TEXT_ENGINE": "ollama"}) == "ollama"
    missing = {"IALP_LLAMA_SERVER": str(tmp_path / "none.exe"), "IALP_GGUF_MODEL": str(model)}
    assert pc_ai_backend.text_engine(missing) != "llamacpp"


def test_ai_role_has_no_ai_settings(server, monkeypatch):
    """Hosted website: the PC model is the only AI and nobody can reconfigure it."""
    monkeypatch.setenv("IALP_DEPLOYMENT_ROLE", "ai")
    monkeypatch.setenv("GEMINI_API_KEY", "should-be-ignored")
    monkeypatch.setenv("IALP_LLM_PROVIDER", "gemini")
    from fastapi.testclient import TestClient
    from app.cloud_ai import gemini_configuration
    from app.database import Base, engine
    from app.main import create_app
    assert gemini_configuration().enabled is False
    Base.metadata.create_all(engine)
    client = TestClient(create_app())
    for method, path in (("PUT", "/api/llm/settings"), ("PUT", "/api/llm/cloud-settings"), ("POST", "/api/llm/cloud-settings/test")):
        response = client.request(method, path, json={})
        assert response.status_code == 403 and "managed" in response.json()["detail"]


def test_ai_role_preference_is_locked_without_llamacpp(monkeypatch):
    monkeypatch.delenv("IALP_LLAMACPP_URL", raising=False)
    monkeypatch.setenv("IALP_DEPLOYMENT_ROLE", "ai")
    monkeypatch.setenv("IALP_LOCAL_TEXT_MODEL", "qwen3.5:4b")
    from app.llm_preferences import get_llm_preference
    from app.models import Role

    class Admin:
        id, role, email = 1, Role.ADMIN, "owner@ialp.local"

    preference = get_llm_preference(Admin(), None)
    assert preference == {"provider": "ollama", "model": "qwen3.5:4b", "locked": True, "managed": True}
