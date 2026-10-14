import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


@pytest.fixture
def ollama_server(monkeypatch):
    requests = []
    answer = {"summary": "Backpropagation calculates gradients for neural networks.", "key_points": ["It calculates gradients."], "study_cards": [{"front": "What does backpropagation calculate?", "back": "Gradients", "source_ref": "lecture.pdf"}], "sources": ["lecture.pdf"], "grounded": True}
    answer["study_cards"][0].update(evidence_excerpt="Backpropagation calculates gradients for neural networks.", source_section="")
    answer["key_point_sources"] = [{"point_index": 0, "source_ref": "lecture.pdf", "evidence_excerpt": "Backpropagation calculates gradients for neural networks.", "source_section": ""}]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"models": [{"name": "custom:latest"}]}).encode())

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            self.send_response(200)
            self.end_headers()
            result=answer
            properties=body.get("format",{}).get("properties",{}) if isinstance(body.get("format"),dict) else {}
            if answer.get("questions"):
                question=answer["questions"][0]
                if "distractors" in properties:
                    result={"question":question["prompt"],"distractors":[v for v in question["options"] if v!=question["answer"]]}
                elif "correct_options" in properties:
                    candidate=json.loads(body["messages"][1]["content"].split("CANDIDATE_JSON\n")[1])
                    result={"option_reasoning":["Checked against fixture"]*4,"correct_options":[candidate["options"].index(candidate["evidence"])],
                            "question_answerable":True,"reason":"Only the evidence-backed answer is correct."}
            self.wfile.write(json.dumps({"message": {"content": json.dumps(result)}}).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    monkeypatch.setenv("IALP_OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield requests, answer
    server.shutdown()
    server.server_close()


def test_selected_ollama_model_generates_grounded_summary(ollama_server):
    from app.model_gateway import run_tool
    requests, _ = ollama_server
    result, _, source = asyncio.run(run_tool("slide-summarizer", {
        "topic": "Backpropagation", "max_study_cards": 1,
        "documents": [{"name": "lecture.pdf", "text": "Backpropagation calculates gradients for neural networks."}],
    }, llm_settings={"provider": "ollama", "model": "custom:latest"}))
    assert result["model_version"] == "ollama:custom:latest"
    assert source == "ollama"
    assert requests[0]["model"] == "custom:latest"
    assert requests[0]["stream"] is False
    assert requests[0]["think"] is False
    assert isinstance(requests[0]["format"], dict)
    assert "Backpropagation" in requests[0]["messages"][1]["content"]


def test_invalid_ollama_output_is_not_replaced_by_baseline(ollama_server):
    from fastapi import HTTPException
    from app.model_gateway import run_tool
    _, answer = ollama_server
    answer.clear()
    with pytest.raises(HTTPException) as error:
        asyncio.run(run_tool("slide-summarizer", {
            "topic": "AI", "documents": [{"name": "lecture.pdf", "text": "Neural networks learn from examples."}],
        }, llm_settings={"provider": "ollama", "model": "custom:latest"}))
    assert error.value.status_code == 502


def test_backend_override_is_isolated_and_restored():
    from ai_services import gpu_backend
    original = gpu_backend.get_backend()
    selected = object()
    assert hasattr(gpu_backend, "use_backend"), "Need a request-scoped backend override"
    with gpu_backend.use_backend(selected):
        assert gpu_backend.get_backend() is selected
        observed = []
        thread = threading.Thread(target=lambda: observed.append(gpu_backend.get_backend()))
        thread.start()
        thread.join()
        assert observed == [original]
    assert gpu_backend.get_backend() is original


def test_hardwired_local_text_model_overrides_stale_saved_qwen_choice(monkeypatch):
    from types import SimpleNamespace

    from app.llm_preferences import get_llm_preference

    monkeypatch.setenv("IALP_LOCAL_TEXT_MODEL", "qwen3.5:9b")
    user = SimpleNamespace(id=3)
    db = SimpleNamespace(get=lambda _model, _id: SimpleNamespace(provider="qwen", model=""))
    assert get_llm_preference(user, db) == {"provider": "ollama", "model": "qwen3.5:9b", "locked": True}


def test_ollama_recovers_from_context_exhaustion_without_parsing_truncated_json(monkeypatch):
    import httpx
    from ai_services.ollama_backend import OllamaBackend

    requests = []
    def post(_client, url, **kwargs):
        requests.append(json.loads(json.dumps(kwargs["json"])))
        data = ({"message": {"content": '{"title":"unfinished'}, "done_reason": "length",
                 "prompt_eval_count": 7997, "eval_count": 195} if len(requests) == 1 else
                {"message": {"content": '{"title":"complete"}'}, "done_reason": "stop"})
        return httpx.Response(200, json=data, request=httpx.Request("POST", url))

    monkeypatch.setenv("IALP_OLLAMA_CONTEXT_TOKENS", "8192")
    monkeypatch.setenv("IALP_OLLAMA_OUTPUT_TOKENS", "2048")
    monkeypatch.setattr(httpx.Client, "post", post)
    assert OllamaBackend("qwen3.5:9b").generate_json(system_prompt="Quiz", user_prompt="Lecture") == {"title": "complete"}
    assert len(requests) == 2
    assert requests[1]["options"]["num_ctx"] >= 7997 + requests[1]["options"]["num_predict"]


def test_ollama_incomplete_response_has_bounded_retry_and_clear_error(monkeypatch):
    import httpx
    from ai_services.ollama_backend import OllamaBackend
    from ai_services.gpu_backend import ModelBackendError

    calls = []
    def post(_client, url, **kwargs):
        calls.append(kwargs["json"])
        return httpx.Response(200, json={"message": {"content": '{"title":"unfinished'},
                                        "done_reason": "length", "prompt_eval_count": 7997},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", post)
    with pytest.raises(ModelBackendError, match="length limit"):
        OllamaBackend("qwen3.5:9b").generate_json(system_prompt="Quiz", user_prompt="Lecture")
    assert len(calls) == 2


@pytest.mark.parametrize("slug,payload,generated", [
    ("quiz-generator", {"topic": "Backpropagation", "question_count": 1, "question_types": ["mcq"], "bloom_levels": ["remember"]}, {"title": "Gradient quiz", "questions": [{"id": "q1", "type": "mcq", "bloom": "remember", "prompt": "What does backpropagation calculate?", "options": ["Gradients", "File sizes", "Course dates", "Passwords"], "answer": "Gradients", "rationale": "Backpropagation calculates gradients for neural networks.", "source_refs": ["lecture.pdf"]}], "sources": ["lecture.pdf"], "grounded": True}),
    ("automated-grader", {"submission": "Backpropagation calculates gradients.", "max_score": 10, "rubric": [{"name": "Accuracy", "description": "Explains gradients", "points": 10}]}, {"score": 10, "max_score": 10, "normalized_score": 1, "confidence": 0.7, "rubric_results": [{"name": "Accuracy", "max_points": 10, "awarded_points": 10, "feedback": "Correct", "evidence": ["calculates gradients"]}], "feedback": "Correct explanation", "requires_teacher_review": True, "final_authority": "teacher"}),
    ("tutoring-chatbot", {"question": "What does backpropagation calculate?"}, {"answer": "The course explains that backpropagation calculates gradients for neural networks.", "hints": ["Find the gradient definition in the lecture."], "follow_up_question": "How might gradients help update weights?", "citations": ["lecture.pdf"], "retrieved_passages": [], "grounded": True, "confidence": 0.7, "notice": "Grounded support"}),
])
def test_same_selected_model_is_used_by_other_llm_tools(ollama_server, slug, payload, generated):
    from app.model_gateway import run_tool
    requests, answer = ollama_server
    answer.clear()
    answer.update(generated)
    if slug == "quiz-generator":
        for question in answer["questions"]:
            question["evidence_excerpt"] = "Backpropagation calculates gradients for neural networks."
    payload = {**payload, "documents": [{"name": "lecture.pdf", "text": "Backpropagation calculates gradients for neural networks."}]}
    result, _, source = asyncio.run(run_tool(slug, payload, llm_settings={"provider": "ollama", "model": "custom:latest"}))
    assert source == "ollama"
    assert result["model_version"] == "ollama:custom:latest"
    assert requests and all(request["model"] == "custom:latest" for request in requests)
    if slug=="quiz-generator":
        assert len(requests)==2
        assert result["questions"][0]["answer"]=="Backpropagation calculates gradients for neural networks."
