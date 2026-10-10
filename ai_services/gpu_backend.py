"""Shared, lazy CUDA inference backend for the Phase 1 services."""

from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
from contextvars import ContextVar
import json
import os
import threading
from typing import Any


DEFAULT_MODEL_ID = "Qwen/Qwen3-4B"


class ModelBackendError(RuntimeError):
    """Raised when the configured model cannot produce a valid result."""


def _repair_mismatched_closers(fragment: str) -> str:
    repaired: list[str] = []
    expected: list[str] = []
    in_string = False
    escaped = False
    index = 0
    while index < len(fragment):
        character = fragment[index]
        if in_string:
            repaired.append(character)
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            index += 1
            continue
        if character == '"':
            in_string = True
            repaired.append(character)
        elif character == "{":
            expected.append("}")
            repaired.append(character)
        elif character == "[":
            expected.append("]")
            repaired.append(character)
        elif character in "]}":
            if len(expected) >= 2 and expected[-1] != character and index + 1 < len(fragment):
                following = fragment[index + 1]
                if following == expected[-1] and character == expected[-2]:
                    repaired.extend((following, character))
                    expected.pop()
                    expected.pop()
                    index += 2
                    continue
            while expected and expected[-1] != character:
                repaired.append(expected.pop())
            if expected:
                expected.pop()
            repaired.append(character)
        else:
            repaired.append(character)
        index += 1
    repaired.extend(reversed(expected))
    return "".join(repaired)


@dataclass(frozen=True)
class BackendConfig:
    backend: str = os.getenv("IALP_AI_BACKEND", "baseline").lower()
    model_id: str = os.getenv("IALP_AI_MODEL_ID", DEFAULT_MODEL_ID)
    device: str = os.getenv("IALP_AI_DEVICE", "cuda").lower()
    require_cuda: bool = os.getenv("IALP_AI_REQUIRE_CUDA", "true").lower() in {"1", "true", "yes"}
    max_input_tokens: int = int(os.getenv("IALP_AI_MAX_INPUT_TOKENS", "8192"))
    max_new_tokens: int = int(os.getenv("IALP_AI_MAX_NEW_TOKENS", "1536"))


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1]).strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start < 0:
            raise ModelBackendError("The model did not return a JSON object")
        depth = 0
        in_string = False
        escaped = False
        end = -1
        for index, character in enumerate(text[start:], start=start):
            if in_string:
                if escaped:
                    escaped = False
                elif character == "\\":
                    escaped = True
                elif character == '"':
                    in_string = False
                continue
            if character == '"':
                in_string = True
            elif character == "{":
                depth += 1
            elif character == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
        if end < 0:
            try:
                value = json.loads(_repair_mismatched_closers(text[start:]))
            except json.JSONDecodeError:
                raise ModelBackendError("The model returned incomplete JSON")
        else:
            try:
                value = json.loads(text[start:end])
            except json.JSONDecodeError as exc:
                fragment = text[start:end]
                try:
                    value = json.loads(_repair_mismatched_closers(fragment))
                except json.JSONDecodeError:
                    nearby = fragment[max(0, exc.pos - 200) : exc.pos + 200]
                    debug = f": {nearby!r}" if os.getenv("IALP_AI_DEBUG_OUTPUT") == "1" else ""
                    raise ModelBackendError(f"The model returned malformed JSON ({exc.msg} at character {exc.pos}){debug}") from exc
    if not isinstance(value, dict):
        raise ModelBackendError("The model response must be a JSON object")
    return value


class TransformersBackend:
    """Loads one instruction model once and serializes access to its GPU."""

    def __init__(self, config: BackendConfig | None = None):
        self.config = config or BackendConfig()
        self._model = None
        self._tokenizer = None
        self._load_lock = threading.Lock()
        self._generation_lock = threading.Lock()
        self._device_name = "not-loaded"
        self._dtype_name = "not-loaded"

    @property
    def enabled(self) -> bool:
        return self.config.backend in {"gpu", "transformers"}

    @property
    def model_version(self) -> str:
        if not self.enabled:
            return "baseline-0.1.0"
        slug = self.config.model_id.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower()
        return f"{slug}-cuda-0.1.0"

    def _load(self) -> None:
        if self._model is not None:
            return
        if not self.enabled:
            raise ModelBackendError("The Transformers backend is disabled")
        with self._load_lock:
            if self._model is not None:
                return
            try:
                import torch
                from transformers import AutoModelForCausalLM, AutoTokenizer
            except ImportError as exc:
                raise ModelBackendError("Install requirements-ai-gpu.txt before enabling the GPU backend") from exc

            cuda_available = torch.cuda.is_available()
            if self.config.require_cuda and not cuda_available:
                raise ModelBackendError("IALP_AI_REQUIRE_CUDA is true, but CUDA is unavailable")
            use_cuda = self.config.device == "cuda" and cuda_available
            device = "cuda:0" if use_cuda else "cpu"
            dtype = torch.bfloat16 if use_cuda and torch.cuda.is_bf16_supported() else (torch.float16 if use_cuda else torch.float32)

            tokenizer = AutoTokenizer.from_pretrained(self.config.model_id, use_fast=True)
            model = AutoModelForCausalLM.from_pretrained(
                self.config.model_id,
                dtype=dtype,
                low_cpu_mem_usage=True,
            )
            model.to(device)
            model.eval()
            self._tokenizer = tokenizer
            self._model = model
            self._device_name = torch.cuda.get_device_name(0) if use_cuda else "CPU"
            self._dtype_name = str(dtype).replace("torch.", "")

    def runtime_status(self, *, load: bool = False) -> dict[str, Any]:
        status: dict[str, Any] = {
            "backend": self.config.backend,
            "enabled": self.enabled,
            "model_id": self.config.model_id,
            "model_version": self.model_version,
            "loaded": self._model is not None,
            "device": self._device_name,
            "dtype": self._dtype_name,
        }
        if load and self.enabled:
            try:
                self._load()
                status.update(loaded=True, device=self._device_name, dtype=self._dtype_name)
            except ModelBackendError as exc:
                status.update(loaded=False, error=str(exc))
        return status

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        self._load()
        import torch

        assert self._model is not None and self._tokenizer is not None
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        template_options = {"tokenize": False, "add_generation_prompt": True}
        try:
            prompt = self._tokenizer.apply_chat_template(messages, enable_thinking=False, **template_options)
        except TypeError:
            prompt = self._tokenizer.apply_chat_template(messages, **template_options)
        encoded = self._tokenizer(
            prompt,
            return_tensors="pt",
            truncation=True,
            max_length=self.config.max_input_tokens,
        ).to(self._model.device)
        with self._generation_lock, torch.inference_mode():
            output = self._model.generate(
                **encoded,
                max_new_tokens=self.config.max_new_tokens,
                do_sample=False,
                pad_token_id=self._tokenizer.eos_token_id,
            )
        generated = output[0, encoded["input_ids"].shape[1] :]
        return _extract_json(self._tokenizer.decode(generated, skip_special_tokens=True))


_BACKEND = TransformersBackend()
_REQUEST_BACKEND = ContextVar("ialp_request_backend", default=None)


def get_backend() -> TransformersBackend:
    return _REQUEST_BACKEND.get() or _BACKEND


@contextmanager
def use_backend(backend):
    """Select a backend for one request without mutating other users' models."""
    token = _REQUEST_BACKEND.set(backend)
    try:
        yield backend
    finally:
        _REQUEST_BACKEND.reset(token)
