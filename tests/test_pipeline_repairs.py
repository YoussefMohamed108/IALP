"""Source-grounded regressions for the failures found in the real lecture trial."""
import re
from io import BytesIO

from PIL import Image, ImageDraw

from ai_services import model_tasks
from ai_services.contracts import SummaryRequest, SourceDocument
from ai_services.quiz_evidence import build_evidence_bank, take_evidence
from app import document_ingestion, vision_gateway
from app.vision_gateway import VisualEvidence, VisionResult


TEXT = "The camera matrix maps world coordinates into image coordinates."


def test_summary_rejects_unsupported_claim_on_card_front(monkeypatch):
    class Backend:
        enabled = supports_schema = strict_errors = True
        model_version = "front-test"
        calls = 0
        def generate_json(self, *, response_schema, **_):
            self.calls += 1
            if self.calls == 1:
                return _summary(key_point_sources=[{"point_index": 0, "source_ref": "camera.pdf", "evidence_excerpt": TEXT}],
                    study_cards=[{"front": "Camera matrices map every point using a 9x9 matrix.", "back": TEXT,
                                  "source_ref": "camera.pdf", "evidence_excerpt": TEXT}])
            assert set(response_schema["properties"]) == {"study_cards"}
            return {"study_cards": [{"front": "What does the camera matrix map?", "back": TEXT,
                                     "source_ref": "camera.pdf", "evidence_excerpt": TEXT}]}
    backend = Backend()
    monkeypatch.setattr(model_tasks, "get_backend", lambda: backend)
    result = model_tasks.summarize(SummaryRequest(documents=[{"name": "camera.pdf", "text": TEXT}], max_key_points=1, max_study_cards=1))
    assert result.study_cards[0].front == "What does the camera matrix map?"
    assert backend.calls == 2


def _summary(**updates):
    return {"summary": TEXT, "key_points": [TEXT], "study_cards": [
        {"front": "What does the camera matrix map?", "back": TEXT, "source_ref": "camera.pdf"}],
        "sources": ["camera.pdf"], "grounded": True, **updates}


def test_summary_schema_enforces_requested_counts(monkeypatch):
    class Backend:
        enabled = supports_schema = True
        model_version = "summary-test"

        def generate_json(self, *, response_schema, **_kwargs):
            assert response_schema["properties"]["key_points"]["maxItems"] == 2
            assert response_schema["properties"]["study_cards"]["minItems"] == 1
            assert response_schema["properties"]["study_cards"]["maxItems"] == 1
            return _summary()

    monkeypatch.setattr(model_tasks, "get_backend", lambda: Backend())
    result = model_tasks.summarize(SummaryRequest(documents=[{"name": "camera.pdf", "text": TEXT}], max_key_points=2, max_study_cards=1))
    assert result.model_version == "summary-test"


def test_summary_repairs_only_rejected_fields_and_preserves_good_cards(monkeypatch):
    class Backend:
        enabled = supports_schema = True
        model_version = "repair-test"
        calls = []

        def generate_json(self, *, user_prompt, response_schema, **_kwargs):
            self.calls.append(user_prompt)
            if len(self.calls) == 1:
                return _summary(key_points=["Bananas power all camera matrices."])
            assert set(response_schema["properties"]) == {"key_points", "key_point_sources"}
            assert "study_cards" not in response_schema["properties"]
            return {"key_points": [TEXT], "key_point_sources": []}

    backend = Backend()
    monkeypatch.setattr(model_tasks, "get_backend", lambda: backend)
    result = model_tasks.summarize(SummaryRequest(documents=[{"name": "camera.pdf", "text": TEXT}], max_key_points=1, max_study_cards=1))
    assert result.model_version == "repair-test"
    assert result.study_cards[0].back == TEXT
    assert result.key_points == [TEXT]
    assert len(backend.calls) == 2


def test_summary_does_not_accept_fabricated_card_quote(monkeypatch):
    class Backend:
        enabled = supports_schema = True
        model_version = "quote-test"

        def generate_json(self, **_kwargs):
            return _summary(study_cards=[{"front": "What does the matrix map?", "back": TEXT,
                "source_ref": "camera.pdf", "evidence_excerpt": "This line was invented."}])

    monkeypatch.setattr(model_tasks, "get_backend", lambda: Backend())
    result = model_tasks.summarize(SummaryRequest(documents=[{"name": "camera.pdf", "text": TEXT}], max_key_points=1, max_study_cards=1))
    assert result.model_version != "quote-test"


def test_summary_repair_does_not_regenerate_valid_card_in_same_array(monkeypatch):
    class Backend:
        enabled = supports_schema = True
        model_version = "slot-test"
        calls = 0
        def generate_json(self, *, response_schema, **_kwargs):
            self.calls += 1
            if self.calls == 1:
                return _summary(study_cards=[_summary()["study_cards"][0],
                    {"front": "What is unsupported?", "back": "Bananas power the camera.", "source_ref": "camera.pdf"}])
            assert set(response_schema["properties"]) == {"study_cards"}
            assert response_schema["properties"]["study_cards"]["maxItems"] == 1
            return {"study_cards": [{"front": "Where are points mapped?", "back": TEXT, "source_ref": "camera.pdf"}]}
    backend = Backend()
    monkeypatch.setattr(model_tasks, "get_backend", lambda: backend)
    result = model_tasks.summarize(SummaryRequest(documents=[{"name": "camera.pdf", "text": TEXT}], max_key_points=1, max_study_cards=2))
    assert result.model_version == "slot-test"
    assert result.study_cards[0].front == "What does the camera matrix map?"
    assert result.study_cards[1].front == "Where are points mapped?"
    assert backend.calls == 2


def test_quiz_label_list_is_not_accepted_as_a_teaching_statement(monkeypatch):
    from ai_services.contracts import QuizRequest
    class Backend:
        enabled = supports_schema = True
        model_version = "labels-test"
        def generate_json(self, **_kwargs):
            return {"title": "Light", "questions": [{"id": "q1", "type": "mcq", "bloom": "remember",
                "prompt": "Which parameters control light efficiency?", "options": ["real-world object, pinhole diameter, focal length", "A", "B", "C"],
                "answer": "real-world object, pinhole diameter, focal length", "rationale": "real-world object, pinhole diameter, focal length",
                "source_refs": ["camera.pdf"], "evidence_excerpt": "real-world object, pinhole diameter, focal length"}],
                "sources": ["camera.pdf"], "grounded": True}
    monkeypatch.setattr(model_tasks, "get_backend", lambda: Backend())
    result = model_tasks.generate_quiz(QuizRequest(topic="light", question_count=1, question_types=["mcq"], bloom_levels=["remember"],
        documents=[{"name": "camera.pdf", "text": "[Slide 32]\nLight efficiency\nThe diagram is labelled: real-world object, pinhole diameter, focal length."}]))
    assert result.model_version != "labels-test"


def test_quiz_concept_guard_catches_extrinsic_definition_rephrasing():
    first = "In the single projection equation, what do the extrinsic parameters correspond to?"
    second = "When decomposing the camera matrix, what do the extrinsic parameters represent?"
    assert model_tasks._quiz_concept(first) == model_tasks._quiz_concept(second)
    assert model_tasks._quiz_concept("What are the dimensions of the extrinsic parameters matrix?") != model_tasks._quiz_concept(first)


def test_summary_second_repair_is_told_not_to_repeat_validated_points(monkeypatch):
    other = "The intrinsic parameters describe the camera internals."
    class Backend:
        enabled = supports_schema = True
        model_version = "avoid-repeat-test"
        calls = 0
        def generate_json(self, *, user_prompt, **_kwargs):
            self.calls += 1
            if self.calls == 1:
                return _summary(key_points=["Bananas power all cameras.", "Oranges power all cameras."])
            if self.calls == 2:
                return {"key_points": [TEXT, "Oranges power all cameras."], "key_point_sources": []}
            assert "Already validated points (do not repeat)" in user_prompt
            return {"key_points": [other], "key_point_sources": []}
    backend = Backend()
    monkeypatch.setattr(model_tasks, "get_backend", lambda: backend)
    result = model_tasks.summarize(SummaryRequest(documents=[{"name": "camera.pdf", "text": TEXT + " " + other}], max_key_points=2, max_study_cards=1))
    assert result.key_points == [TEXT, other]


def test_summary_resolves_source_ids_to_server_owned_quotes(monkeypatch):
    class Backend:
        enabled = supports_schema = True
        strict_errors = True
        model_version = "source-id-test"
        def generate_json(self, *, response_schema, **_kwargs):
            assert "evidence_id" in response_schema["$defs"]["StudyCard"]["properties"]
            return {"summary": TEXT, "key_points": [TEXT], "key_point_sources": [{"point_index": 0, "evidence_id": "s0"}],
                    "study_cards": [{"front": "What does the camera matrix map?", "back": TEXT, "evidence_id": "s0"}], "sources": [], "grounded": True}
    monkeypatch.setattr(model_tasks, "get_backend", lambda: Backend())
    result = model_tasks.summarize(SummaryRequest(documents=[{"name": "camera.pdf", "text": TEXT}], max_key_points=1, max_study_cards=1))
    assert result.study_cards[0].evidence_excerpt == TEXT
    assert result.key_point_sources[0].source_ref == "camera.pdf"


def test_grounding_does_not_ignore_invented_numeric_dimensions():
    assert not model_tasks._supported_claim("The homography matrix has dimensions 4 x 4.", "The homography matrix has dimensions 3 x 3.")
    assert not model_tasks._supported_quiz_claim("The homography matrix has dimensions 4 x 4.", "The homography matrix has dimensions 3 x 3.")


def test_grounding_rejects_swapped_dimension_roles():
    evidence = "Extrinsic parameters (4 x 4) map world-to-camera. Intrinsic parameters (3 x 3) describe camera internals. Perspective projection (3 x 4) maps 3D to 2D."
    bad = "A 3x3 perspective projection combines with 3x4 extrinsic parameters."
    assert not model_tasks._supported_claim(bad, evidence)
    assert not model_tasks._supported_quiz_claim(bad, evidence)


def test_summary_omits_duplicate_cards_honestly_after_bounded_repairs(monkeypatch):
    class Backend:
        enabled = supports_schema = True
        model_version = "partial-summary-test"
        def generate_json(self, **_kwargs):
            return _summary(study_cards=[_summary()["study_cards"][0]] * 2)
    monkeypatch.setattr(model_tasks, "get_backend", lambda: Backend())
    result = model_tasks.summarize(SummaryRequest(documents=[{"name": "camera.pdf", "text": TEXT}], max_key_points=1, max_study_cards=2))
    assert result.partial is True
    assert len(result.study_cards) == 1
    assert "1 of 2" in result.notice


def test_unanswered_review_question_is_not_teaching_evidence():
    assert not model_tasks._teaching_quote("What is the effect of doubling the pinhole diameter?")
    assert model_tasks._teaching_quote("What is the size of the homography matrix? Answer: 3 x 3")


def test_summary_covers_each_source_when_point_budget_allows(monkeypatch):
    other = "The intrinsic parameters describe the camera internals."
    third = "The homography matrix has dimensions 3 x 3."
    class Backend:
        enabled = supports_schema = strict_errors = True
        model_version = "coverage-test"
        calls = 0
        def generate_json(self, *, user_prompt, **_kwargs):
            self.calls += 1
            if self.calls == 1:
                return {"summary": TEXT, "key_points": [TEXT, other], "key_point_sources": [{"point_index": 0, "evidence_id": "s0"}, {"point_index": 1, "evidence_id": "s0"}],
                        "study_cards": [{"front": "What maps coordinates?", "back": TEXT, "evidence_id": "s0"}], "sources": [], "grounded": True}
            # Evidence IDs are server-owned and may shift when another source
            # supplies several facts; bind the fake repair to its real source.
            evidence_id = re.search(r'<evidence id="([^"]+)" source="b.pdf"', user_prompt).group(1)
            return {"key_points": [third], "key_point_sources": [{"point_index": 0, "evidence_id": evidence_id}]}
    backend = Backend()
    monkeypatch.setattr(model_tasks, "get_backend", lambda: backend)
    result = model_tasks.summarize(SummaryRequest(documents=[{"name": "a.pdf", "text": TEXT + " " + other}, {"name": "b.pdf", "text": third}], max_key_points=2, max_study_cards=1))
    assert {item.source_ref for item in result.key_point_sources} == {"a.pdf", "b.pdf"}


def test_quiz_plan_avoids_same_concept_on_different_slides_and_documents():
    documents = [SourceDocument(name="a.pptx", text="[Slide 1]\nDescribing both lens and pinhole cameras\nWe assume that the focus distance of the lens camera is equal to the focal length of the pinhole camera.\n\n[Slide 2]\nAperture diameter\nThe aperture diameter controls the amount of light entering the camera."),
        SourceDocument(name="b.pptx", text="[Slide 3]\nDescribing both lens and pinhole cameras\nWe use only central rays and assume the lens camera is in focus.\n\n[Slide 4]\nHomography matrix\nThe homography matrix has dimensions 3 x 3 and eight degrees of freedom.")]
    bank = build_evidence_bank(documents, "course lecture")
    used = set()
    first = take_evidence(bank, "a.pptx", used)
    second = take_evidence(bank, "b.pptx", used)
    assert first is not None and second is not None
    assert first.focus != second.focus


def _picture(color, formula=False):
    image = Image.new("RGB", (600, 250), color)
    if formula:
        ImageDraw.Draw(image).text((20, 70), "A = U Sigma V^T", fill="black")
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def test_vision_selects_late_equations_instead_of_only_first_photographs(tmp_path, monkeypatch):
    monkeypatch.setenv("IALP_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("IALP_VISION_MAX_IMAGES", "2")
    candidates = [(f"Slide {i + 1}, image 1", _picture((i * 10, 100, 100)), "Campus photograph") for i in range(5)]
    candidates.append(("Slide 90, image 1", _picture("white", True), "Solving the homography matrix using DLT and SVD"))
    monkeypatch.setattr(vision_gateway, "_candidate_images", lambda *_: iter(candidates))

    class Provider:
        model_id = "selection-test"
        refs = []

        def ready(self):
            return True, ""

        def describe(self, _image, *, source_ref, nearby_text):
            self.refs.append(source_ref)
            return VisualEvidence(source_ref, "A = U Sigma V^T", "")

    provider = Provider()
    result = vision_gateway.analyze_document_images(tmp_path / "lecture.pptx", ".pptx", provider)
    assert "Slide 90, image 1" in provider.refs
    assert len(provider.refs) == 2
    assert result.status == "partial"
    assert result.candidate_count == 6


def test_vision_cache_is_sensitive_to_nearby_slide_context(tmp_path, monkeypatch):
    monkeypatch.setenv("IALP_STORAGE_DIR", str(tmp_path / "storage"))
    blob = _picture("white", True)
    candidates = [("Slide 1", blob, "Camera coordinates")]
    monkeypatch.setattr(vision_gateway, "_candidate_images", lambda *_: iter(candidates))

    class Provider:
        model_id = "context-test"
        calls = 0
        def ready(self): return True, ""
        def describe(self, _image, *, source_ref, nearby_text):
            self.calls += 1
            return VisualEvidence(source_ref, nearby_text, "")

    provider = Provider()
    vision_gateway.analyze_document_images(tmp_path / "lecture.pptx", ".pptx", provider)
    candidates[0] = ("Slide 2", blob, "Homography coordinates")
    result = vision_gateway.analyze_document_images(tmp_path / "lecture.pptx", ".pptx", provider)
    assert provider.calls == 2
    assert result.evidence[0].visible_text == "Homography coordinates"


def test_document_extraction_is_reused_and_file_changes_invalidate_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("IALP_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("IALP_VISION_MODEL", "cached-model")
    path = tmp_path / "lecture.txt"
    path.write_text(TEXT, encoding="utf-8")
    calls = []
    monkeypatch.setattr(document_ingestion, "analyze_document_images", lambda *_: (calls.append(1) or VisionResult()))
    first = document_ingestion.extract_document_with_vision(path, ".txt")
    second = document_ingestion.extract_document_with_vision(path, ".txt")
    assert first == second and len(calls) == 1
    path.write_text(TEXT + " The matrix has dimensions 3 x 4.", encoding="utf-8")
    third = document_ingestion.extract_document_with_vision(path, ".txt")
    assert third[0] != first[0] and len(calls) == 2


def test_pptx_formula_fragments_are_grouped_in_slide_layout(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_picture(BytesIO(_picture("white", True)), Inches(1), Inches(1), width=Inches(2))
    slide.shapes.add_picture(BytesIO(_picture("white", True)), Inches(4), Inches(1), width=Inches(2))
    path = tmp_path / "fragments.pptx"
    presentation.save(path)
    candidates = list(vision_gateway._candidate_images(path, ".pptx"))
    assert len(candidates) == 1
    assert candidates[0][0] == "Slide 1, image layout"


def test_text_model_requests_keep_model_warm(monkeypatch):
    import httpx
    from ai_services.ollama_backend import OllamaBackend
    calls = []
    def post(_client, url, **kwargs):
        calls.append(kwargs["json"])
        return httpx.Response(200, json={"message": {"content": '{}'}}, request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx.Client, "post", post)
    OllamaBackend("test").generate_json(system_prompt="test", user_prompt="test")
    assert calls[0]["keep_alive"] == "30m"


def test_course_summary_reuses_all_visible_ordered_chunks_without_semantic_call(monkeypatch):
    import asyncio
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.database import Base
    from app.models import ContentDocument, ContentChunk
    from app import learning_runtime
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    async def unexpected_search(*_args):
        raise AssertionError("Whole-lecture summaries should reuse stored chunks, not query eight fragments")
    monkeypatch.setattr(learning_runtime, "semantic_course_search", unexpected_search)
    with Session(engine) as db:
        for index in range(7):
            document = ContentDocument(course_id=1 if index < 6 else 2, uploaded_by_id=1,
                                       original_name=f"lecture-{index}.txt", status="ready", is_visible=index != 5)
            db.add(document)
            db.flush()
            for ordinal in reversed(range(12)):
                text = f"[Slide {ordinal + 1}] The matrix maps coordinates {index}:{ordinal}."
                db.add(ContentChunk(course_id=document.course_id, document_id=document.id, ordinal=ordinal, text=text, char_count=len(text)))
        db.flush()
        payload = asyncio.run(learning_runtime.add_course_context("slide-summarizer", {"topic": "course"}, 1, db))
        assert len(payload["documents"]) == 5
        assert all("Slide 12" in document["text"] for document in payload["documents"])
        assert all(document["text"].index("Slide 1]") < document["text"].index("Slide 12]") for document in payload["documents"])
        assert not any(document["name"] in {"lecture-5.txt", "lecture-6.txt"} for document in payload["documents"])
    engine.dispose()
