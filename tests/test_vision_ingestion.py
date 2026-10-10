from __future__ import annotations

from io import BytesIO
import json

import httpx
import pytest
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Inches

from app.document_ingestion import extract_document_with_vision
from app.vision_gateway import OllamaVisionProvider, VisualEvidence, _prepare_image, analyze_document_images


def _lecture_with_image(path):
    picture = BytesIO()
    Image.effect_noise((600, 400), 40).convert("RGB").save(picture, format="PNG")
    picture.seek(0)
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text = "Camera coordinates"
    slide.shapes.add_picture(picture, Inches(1), Inches(2), width=Inches(5))
    presentation.save(path)


class FakeVisionProvider:
    model_id = "test-vision"

    def __init__(self):
        self.calls = 0

    def ready(self):
        return True, ""

    def describe(self, image, *, source_ref, nearby_text):
        self.calls += 1
        assert image.startswith(b"\x89PNG")
        assert "Camera coordinates" in nearby_text
        return VisualEvidence(source_ref, "f = 35 mm", "The diagram shows a pinhole camera and image plane.")


def test_local_vision_evidence_is_source_labelled_and_cached(tmp_path, monkeypatch):
    path = tmp_path / "lecture.pptx"
    _lecture_with_image(path)
    monkeypatch.setenv("IALP_STORAGE_DIR", str(tmp_path / "storage"))
    provider = FakeVisionProvider()
    first = analyze_document_images(path, ".pptx", provider)
    second = analyze_document_images(path, ".pptx", provider)
    assert first.status == second.status == "complete"
    assert provider.calls == 1
    assert "Slide 1" in first.as_text()
    assert "f = 35 mm" in first.as_text()


def test_unavailable_local_vision_keeps_native_lecture_text(tmp_path, monkeypatch):
    path = tmp_path / "lecture.pptx"
    _lecture_with_image(path)

    class UnavailableProvider(FakeVisionProvider):
        def ready(self):
            return False, "Vision model is not installed."

    import app.document_ingestion as ingestion

    original = ingestion.analyze_document_images
    monkeypatch.setattr(ingestion, "analyze_document_images", lambda p, e: original(p, e, UnavailableProvider()))
    text, sections, images, vision = extract_document_with_vision(path, ".pptx")
    assert "Camera coordinates" in text
    assert sections == images == 1
    assert vision.status == "unavailable"
    assert "not installed" in vision.detail


def test_transparent_formula_is_composited_on_white_and_upscaled():
    original = Image.new("RGBA", (300, 100), (0, 0, 0, 0))
    ImageDraw.Draw(original).text((10, 10), "K = f", fill="black")
    source = BytesIO()
    original.save(source, format="PNG")
    prepared = Image.open(BytesIO(_prepare_image(source.getvalue())))
    assert prepared.width > original.width
    assert prepared.getpixel((0, 0)) == (255, 255, 255)


def test_ollama_vision_connection_failure_does_not_claim_process_is_stopped(monkeypatch):
    class FailingClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def get(self, url):
            raise httpx.ConnectError("connection refused", request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "Client", FailingClient)
    ready, detail = OllamaVisionProvider().ready()
    assert not ready
    assert "could not connect" in detail.lower()
    assert "not running" not in detail.lower()


def test_qwen35_vision_disables_thinking_to_preserve_extraction_budget(monkeypatch):
    original_client = httpx.Client

    def handle(request):
        body = json.loads(request.content)
        # Reproduce the real 450-token response: thinking consumes the budget
        # without emitting the structured image transcription.
        if body.get("think") is not False:
            return httpx.Response(200, json={"done_reason": "length", "message": {"content": "", "thinking": "..."}})
        return httpx.Response(200, json={"done_reason": "stop", "message": {"content": json.dumps({
            "contains_academic_content": True, "visible_text": "A = U Sigma V^T", "description": ""})}})

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(transport=httpx.MockTransport(handle), **kwargs))
    result = OllamaVisionProvider("qwen3.5:9b").describe(b"image", source_ref="Slide 56", nearby_text="Solving H using DLT")
    assert result.visible_text == "A = U Sigma V^T"


def test_vision_rejects_length_stopped_output_even_if_it_is_parseable(monkeypatch):
    original_client = httpx.Client

    def handle(_request):
        return httpx.Response(200, json={"done_reason": "length", "message": {"content": json.dumps({
            "contains_academic_content": True, "visible_text": "partial matrix", "description": ""})}})

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(transport=httpx.MockTransport(handle), **kwargs))
    with pytest.raises(ValueError, match="length limit"):
        OllamaVisionProvider("qwen3.5:9b").describe(b"image", source_ref="Slide 56", nearby_text="DLT")
