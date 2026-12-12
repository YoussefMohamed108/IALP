"""llama.cpp (llama-server) adapter: one local GGUF model for text and vision.

The PC backend can run a single multimodal GGUF (for example Qwen3-VL-8B with
its mmproj file) through llama.cpp's own ``llama-server``, the same way the
owner's Aether assistant does, instead of needing Ollama. llama-server speaks
the OpenAI chat API, so this module talks to ``/v1/chat/completions``.

It is enabled when ``IALP_LLAMACPP_URL`` is set (scripts/pc_ai_backend.py sets
it after starting llama-server). While enabled, the "ollama" text and vision
provider paths are served by this model.
"""
from __future__ import annotations

import base64
import logging
import os

import httpx

from .generation_common import ModelBackendError, _extract_json

logger = logging.getLogger("ialp.ai")
DEFAULT_ALIAS = "qwen3-vl-8b"


def llamacpp_url() -> str:
    return os.getenv("IALP_LLAMACPP_URL", "").strip().rstrip("/")


def llamacpp_enabled() -> bool:
    return bool(llamacpp_url())


def llamacpp_model() -> str:
    return os.getenv("IALP_LLAMACPP_MODEL_NAME", DEFAULT_ALIAS).strip() or DEFAULT_ALIAS


def _output_tokens() -> int:
    return max(1024, int(os.getenv("IALP_LLAMACPP_OUTPUT_TOKENS", "2048")))


def _timeout() -> float:
    return float(os.getenv("IALP_LLAMACPP_TIMEOUT_SECONDS", "240"))


def chat(messages: list[dict], *, max_tokens: int, response_schema=None, timeout: float | None = None) -> dict:
    """One non-streaming chat completion. Returns the first choice."""
    body = {
        "model": llamacpp_model(),
        "messages": messages,
        "stream": False,
        "temperature": 0,
        "max_tokens": max_tokens,
        # Qwen3 templates honour this; templates without thinking ignore it.
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": ({"type": "json_schema", "json_schema": {"name": "result", "schema": response_schema}}
                            if isinstance(response_schema, dict) else {"type": "json_object"}),
    }
    with httpx.Client(timeout=timeout or _timeout(), trust_env=False) as client:
        response = client.post(f"{llamacpp_url()}/v1/chat/completions", json=body)
        response.raise_for_status()
    data = response.json()
    if data.get("error"):
        raise ModelBackendError("The local llama.cpp model could not generate a response")
    return data["choices"][0]


def server_status(timeout: float = 5) -> tuple[bool, str, bool]:
    """(ready, detail, has_vision) for the running llama-server."""
    base = llamacpp_url()
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            health = client.get(f"{base}/health")
            if health.status_code == 503:
                return False, "The local model is still loading on the PC.", False
            health.raise_for_status()
            vision = True
            try:
                props = client.get(f"{base}/props")
                if props.status_code == 200:
                    modalities = props.json().get("modalities")
                    if isinstance(modalities, dict):
                        vision = bool(modalities.get("vision"))
            except (httpx.HTTPError, ValueError):
                pass
            return True, "", vision
    except httpx.TimeoutException:
        return False, f"llama-server at {base} did not answer within {timeout:g} seconds; it may be busy.", False
    except httpx.HTTPError:
        return False, f"Could not connect to llama-server at {base}. Restart the IALP AI backend on the PC.", False


class LlamaCppBackend:
    enabled = True
    strict_errors = True
    supports_schema = True
    supports_answer_first_quiz = True
    preferred_quiz_batch_size = 1

    def __init__(self, model: str | None = None):
        self.model = model or llamacpp_model()
        self.model_version = f"llamacpp:{self.model}"

    def generate_json(self, *, system_prompt: str, user_prompt: str, response_schema=None) -> dict:
        from app.ai_progress import check_cancelled
        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]
        max_tokens = _output_tokens()
        try:
            for attempt in range(2):
                check_cancelled()
                choice = chat(messages, max_tokens=max_tokens, response_schema=response_schema)
                check_cancelled()
                if choice.get("finish_reason") != "length":
                    return _extract_json(choice["message"]["content"])
                logger.warning("llama.cpp %s response truncated at %d tokens (attempt %d)", self.model, max_tokens, attempt + 1)
                max_tokens = min(max_tokens * 2, 4096)
            raise ModelBackendError("The AI response reached its length limit before completing. Try a smaller request or fewer lecture attachments.")
        except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as error:
            raise ModelBackendError("The local llama.cpp model is unavailable or returned an invalid response. "
                                    "Check that the IALP AI backend is running on the PC.") from error


class LlamaCppVisionProvider:
    """Reads lecture images with the same multimodal GGUF (needs its mmproj)."""

    def __init__(self, model_id: str | None = None):
        self.model_id = f"llamacpp:{model_id or llamacpp_model()}"

    def ready(self) -> tuple[bool, str]:
        ready, detail, vision = server_status()
        if ready and not vision:
            return False, "The local llama.cpp model was started without its mmproj file, so it cannot read images."
        return ready, detail

    def describe(self, image: bytes, *, source_ref: str, nearby_text: str):
        from app.vision_gateway import VisualEvidence, _is_equation, vision_prompt
        import json
        content = [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(image).decode("ascii")}},
            {"type": "text", "text": vision_prompt(source_ref, nearby_text)},
        ]
        choice = chat([{"role": "user", "content": content}], max_tokens=450,
                      timeout=float(os.getenv("IALP_VISION_IMAGE_TIMEOUT_SECONDS", "90")))
        if choice.get("finish_reason") == "length":
            raise ValueError("Vision response reached its length limit; incomplete evidence was rejected.")
        parsed = json.loads(choice["message"]["content"])
        if not isinstance(parsed, dict):
            raise ValueError("Vision model did not return an object")
        if parsed.get("contains_academic_content") is False:
            return VisualEvidence(source_ref, "", "")
        visible = str(parsed.get("visible_text") or "").replace("�", "").strip()[:1800]
        description = str(parsed.get("description") or "").replace("�", "").strip()[:1800]
        if _is_equation(visible):
            description = ""
        return VisualEvidence(source_ref, visible, description)
