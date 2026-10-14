"""Ollama adapter requiring no Torch, Transformers, or local Qwen weights."""
import os
import logging

import httpx

from .generation_common import ModelBackendError, _extract_json


logger = logging.getLogger("ialp.ai")


def ollama_url() -> str:
    return os.getenv("IALP_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")


class OllamaBackend:
    enabled = True
    strict_errors = True
    supports_schema = True
    supports_answer_first_quiz = True
    # Local models are more reliable with one constrained question per call;
    # batching several IDs/Bloom levels caused rejection loops and truncation.
    preferred_quiz_batch_size = 1

    def __init__(self, model: str):
        self.model = model
        self.model_version = f"ollama:{model}"

    def generate_json(self, *, system_prompt: str, user_prompt: str, response_schema=None) -> dict:
        from app.ai_progress import check_cancelled
        check_cancelled()
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            "stream": False,
            "think": False,
            "keep_alive": os.getenv("IALP_OLLAMA_KEEP_ALIVE", "30m"),
            "format": response_schema or "json",
            "options": {
                "temperature": 0,
                "num_ctx": max(4096, int(os.getenv("IALP_OLLAMA_CONTEXT_TOKENS", "16384"))),
                "num_predict": max(1024, int(os.getenv("IALP_OLLAMA_OUTPUT_TOKENS", "2048"))),
            },
        }
        try:
            with httpx.Client(timeout=float(os.getenv("IALP_OLLAMA_TIMEOUT_SECONDS", "180")), trust_env=False) as client:
                for attempt in range(2):
                    check_cancelled()
                    response = client.post(f"{ollama_url()}/api/chat", json=body)
                    check_cancelled()
                    response.raise_for_status()
                    data = response.json()
                    if data.get("error"):
                        raise ModelBackendError("Ollama could not generate a response")
                    # A length stop is not a complete structured answer. In
                    # particular, dense equations can consume most of a small
                    # context window before any output has been generated.
                    if data.get("done_reason") != "length":
                        return _extract_json(data["message"]["content"])
                    options = body["options"]
                    prompt_tokens = int(data.get("prompt_eval_count", 0))
                    logger.warning("Ollama %s response truncated: prompt_tokens=%d output_tokens=%s context=%d attempt=%d",
                                   self.model, prompt_tokens, data.get("eval_count"), options["num_ctx"], attempt + 1)
                    if attempt == 0:
                        # Reserve a complete output after the measured input.
                        # Cap automatic expansion to keep local GPU work bounded.
                        options["num_predict"] = min(options["num_predict"] * 2, 4096)
                        options["num_ctx"] = min(max(options["num_ctx"] * 2,
                                                     prompt_tokens + options["num_predict"] + 1024), 32768)
                raise ModelBackendError("The AI response reached its length limit before completing. Try a smaller request or fewer lecture attachments.")
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as error:
            raise ModelBackendError("Ollama is unavailable or returned an invalid response. Check that Ollama is running and the selected model supports text chat and JSON output.") from error
