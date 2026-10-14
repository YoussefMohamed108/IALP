import json
from io import BytesIO
from types import SimpleNamespace

import httpx
from PIL import Image
from sqlalchemy import create_engine, text

from app import cloud_ai, migrations, vision_gateway
from app.cloud_ai import GeminiConfiguration


def test_mixed_mode_routes_images_only_to_ollama(tmp_path, monkeypatch):
    configuration = GeminiConfiguration(enabled=True, vision_provider="ollama", local_vision_model="qwen3.5:9b")
    monkeypatch.setattr(cloud_ai, "gemini_configuration", lambda: configuration)
    monkeypatch.setattr(vision_gateway, "settings", SimpleNamespace(storage_dir=tmp_path))
    image = BytesIO()
    Image.new("RGB", (200, 100), "white").save(image, "PNG")
    monkeypatch.setattr(vision_gateway, "_candidate_images", lambda *_: iter([("Slide 1", image.getvalue(), "Camera")]))
    destinations = []
    original = httpx.Client
    def handle(request):
        destinations.append(str(request.url))
        assert "google" not in request.url.host
        assert "x-goog-api-key" not in request.headers
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": "qwen3.5:9b"}]})
        assert json.loads(request.content)["model"] == "qwen3.5:9b"
        return httpx.Response(200, json={"done_reason": "stop", "message": {"content": json.dumps({
            "contains_academic_content": True, "visible_text": "Camera coordinates", "description": "Image plane"})}})
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs))
    result = vision_gateway.analyze_document_images(tmp_path / "lecture.pptx", ".pptx")
    assert result.status == "complete"
    assert "Camera coordinates" in result.as_text()
    assert len(destinations) == 2


def test_legacy_vision_selection_preserves_provider_behaviour(monkeypatch):
    monkeypatch.setenv("IALP_VISION_PROVIDER", "off")
    assert GeminiConfiguration(enabled=True).effective_vision_provider == "gemini"
    assert GeminiConfiguration(enabled=False).effective_vision_provider == "off"


def test_additive_vision_migration_preserves_existing_key(monkeypatch):
    old = create_engine("sqlite:///:memory:")
    with old.begin() as db:
        db.execute(text("CREATE TABLE content_documents (id INTEGER PRIMARY KEY, course_id INTEGER)"))
        db.execute(text("CREATE TABLE cloud_ai_settings (id INTEGER PRIMARY KEY, enabled BOOLEAN, api_key_encrypted TEXT)"))
        db.execute(text("INSERT INTO cloud_ai_settings VALUES (1, 1, 'existing-ciphertext')"))
    monkeypatch.setattr(migrations, "engine", old)
    migrations.upgrade_schema()
    migrations.upgrade_schema()
    with old.connect() as db:
        row = db.execute(text("SELECT vision_provider, local_vision_model, api_key_encrypted FROM cloud_ai_settings")).one()
        assert tuple(row) == ("auto", "", "existing-ciphertext")
