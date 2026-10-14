import httpx
import pytest

from ai_services import gemini_backend
from ai_services.gpu_backend import ModelBackendError


def test_discovery_paginates_filters_and_does_not_put_key_in_url(monkeypatch):
    assert callable(getattr(gemini_backend, "discover_models", None))
    calls = []
    pages = [
        {"models": [{"name": "models/gemini-2.5-flash", "displayName": "Flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]}], "nextPageToken": "page2"},
        {"models": [{"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-2.5-flash-preview-tts", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-2.5-pro", "displayName": "Pro", "supportedGenerationMethods": ["generateContent"]}]},
    ]
    def get(client, url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(200, json=pages.pop(0), request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx.Client, "get", get)
    result = gemini_backend.discover_models("test-key-not-real")
    assert [entry["id"] for entry in result] == ["gemini-2.5-flash", "gemini-2.5-pro"]
    assert calls[1][1]["params"]["pageToken"] == "page2"
    assert all("test-key-not-real" not in url for url, _ in calls)


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_discovery_errors_do_not_expose_provider_response(monkeypatch, status):
    assert callable(getattr(gemini_backend, "discover_models", None))
    def get(client, url, **kwargs):
        return httpx.Response(status, json={"error": "SECRET testing key"}, request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx.Client, "get", get)
    with pytest.raises(ModelBackendError) as error:
        gemini_backend.discover_models("SECRET testing key")
    assert "SECRET" not in str(error.value)


def test_private_model_input_does_not_store_extracted_lecture_again():
    from app.routers.tools import privacy_safe_input
    payload = {"topic": "Camera", "documents": [{"name": "lecture.pdf", "text": "private lecture content"}],
               "history": [{"role": "user", "content": "private chat"}]}
    stored = privacy_safe_input("slide-summarizer", payload)
    assert "private lecture content" not in str(stored)
    assert "private chat" not in str(stored)
    assert stored["topic"] == "Camera"
    assert payload["documents"][0]["text"] == "private lecture content"
