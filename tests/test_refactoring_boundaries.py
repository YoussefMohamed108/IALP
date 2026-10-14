"""Behavior and packaging boundaries for the source cleanup/refactor."""
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("module", ["gemini_backend", "ollama_backend", "presentation"])
def test_lightweight_adapters_do_not_initialize_gpu_configuration(module):
    environment = {**os.environ, "IALP_AI_MAX_INPUT_TOKENS": "not-a-number"}
    result = subprocess.run(
        [sys.executable, "-c", f"import sys; import ai_services.{module}; "
         "assert 'ai_services.gpu_backend' not in sys.modules; "
         "assert 'ai_services.model_tasks' not in sys.modules; "
         "assert 'torch' not in sys.modules"],
        cwd=ROOT, env=environment, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_generation_compatibility_exports_preserve_error_and_parser_identity():
    from ai_services import generation_common, gpu_backend

    assert gpu_backend.ModelBackendError is generation_common.ModelBackendError
    assert gpu_backend._extract_json is generation_common._extract_json
    assert gpu_backend._repair_mismatched_closers is generation_common._repair_mismatched_closers
    assert generation_common._extract_json('result: {"ok":true} trailing') == {"ok": True}
    with pytest.raises(generation_common.ModelBackendError):
        generation_common._extract_json('[1, 2]')


def test_grounding_compatibility_exports_are_not_duplicate_implementations():
    from ai_services import grounding, model_tasks

    for name in ("_content_terms", "_supported_claim", "_numbers_supported",
                 "_negation_supported", "_coordinate_relations_supported",
                 "_repeated_quiz_prompt", "summary_is_readable"):
        assert getattr(model_tasks, name) is getattr(grounding, name)


def test_chat_routing_compatibility_exports_preserve_the_permission_boundary():
    from app import assistant_routing
    from app.routers import assistant
    from app.models import Role

    for name in ("parse_tool_command", "route_tools", "route_prompt"):
        assert getattr(assistant, name) is getattr(assistant_routing, name)
    assert assistant_routing.route_tools("Summarize the lecture and make 10 MCQs", Role.STUDENT) == [
        "slide-summarizer", "quiz-generator",
    ]
    with pytest.raises(HTTPException):
        assistant_routing.parse_tool_command("/grader score my submission")


@pytest.mark.parametrize("role,owner,expected", [
    ("admin", False, None), ("teacher", True, None),
    ("teacher", False, 403), ("student", True, 403), ("advisor", True, 403),
])
def test_course_management_reuses_the_single_access_guard(role, owner, expected):
    from app.access import require_course_management
    from app.models import Role

    course = SimpleNamespace(id=7, teacher_id=12 if owner else 99)
    db = SimpleNamespace(get=lambda *_: course)
    user = SimpleNamespace(id=12, role=Role(role), can_advise=True)
    if expected is None:
        assert require_course_management(7, user, db) is course
    else:
        with pytest.raises(HTTPException) as caught:
            require_course_management(7, user, db)
        assert caught.value.status_code == expected


def test_missing_course_still_returns_404():
    from app.access import require_course_management
    from app.models import Role

    with pytest.raises(HTTPException) as caught:
        require_course_management(7, SimpleNamespace(id=12, role=Role.ADMIN),
                                  SimpleNamespace(get=lambda *_: None))
    assert caught.value.status_code == 404


def test_refactored_frontend_modules_are_bundled_for_web(tmp_path):
    from scripts.build_web_frontend import build

    build("https://backend.example.com", tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    for name in ("ui-utils.js", "api-client.js", "tool-results.js", "llm-settings.js"):
        assert f'/static/{name}' in html
        assert (tmp_path / "static" / name).is_file()
    assert html.index('/static/ui-utils.js') < html.index('/static/app.js')
    assert html.index('/static/api-client.js') < html.index('/static/app.js')
    assert html.index('/static/tool-results.js') < html.index('/static/app.js')
    assert html.index('/static/app.js') < html.index('/static/llm-settings.js')
