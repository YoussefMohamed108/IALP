"""Gemini REST adapter shared by text tools and document vision, without GPU imports."""
import base64
import json
import os
import re

import httpx

from .generation_common import ModelBackendError

GEMINI_ORIGIN = "https://generativelanguage.googleapis.com/v1beta"


def discover_models(api_key):
    """List JSON-capable chat candidates; metadata does not prove quota or vision support."""
    found = {}
    params = {"pageSize": 100}
    try:
        with httpx.Client(timeout=15, trust_env=False) as client:
            for _ in range(10):
                response = client.get(f"{GEMINI_ORIGIN}/models", params=params,
                                      headers={"x-goog-api-key": api_key})
                if response.status_code >= 400:
                    raise ModelBackendError(f"Gemini model discovery failed (HTTP {response.status_code}). Check your API key, restrictions and quota, then refresh.")
                data = response.json()
                for entry in data.get("models", []):
                    model = entry.get("name", "").removeprefix("models/")
                    if (re.fullmatch(r"gemini-[A-Za-z0-9._-]{1,90}", model)
                            and "generateContent" in entry.get("supportedGenerationMethods", [])
                            and not any(word in model for word in ("tts", "audio", "live", "embedding", "image", "robotics"))):
                        found[model] = {"id": model, "display_name": entry.get("displayName") or model}
                token = data.get("nextPageToken")
                if not token:
                    return [found[model] for model in sorted(found)]
                params["pageToken"] = token
        raise ModelBackendError("The model list was too large. Retry discovery later.")
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        raise ModelBackendError("Cannot reach Gemini to discover models. Check your connection and retry.") from None


class GeminiBackend:
    enabled = True
    strict_errors = True
    supports_schema = True
    supports_answer_first_quiz = True

    def __init__(self, model, api_key):
        if not re.fullmatch(r"gemini-[A-Za-z0-9._-]{1,90}", model):
            raise ModelBackendError("Choose a valid Gemini model ID.")
        self.model = model
        self._api_key = api_key
        self.model_version = f"gemini:{model}"

    def generate_json(self, *, system_prompt, user_prompt, response_schema=None, image=None):
        from app.ai_progress import check_cancelled
        check_cancelled()
        parts = [{"text": user_prompt}]
        if image is not None:
            parts.append({"inlineData": {"mimeType": "image/png", "data": base64.b64encode(image).decode("ascii")}})
        config = {"temperature": 0, "maxOutputTokens": int(os.getenv("IALP_GEMINI_OUTPUT_TOKENS", "8192")),
                  "responseMimeType": "application/json"}
        if response_schema:
            config["responseJsonSchema"] = response_schema
        # Family-specific controls avoid unsupported-parameter errors.
        if self.model.startswith("gemini-3"):
            config["thinkingConfig"] = {"thinkingLevel": "LOW"}
        elif self.model.startswith("gemini-2.5-flash"):
            config["thinkingConfig"] = {"thinkingBudget": 0}
        body = {"systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": parts}], "generationConfig": config}
        try:
            with httpx.Client(timeout=float(os.getenv("IALP_GEMINI_TIMEOUT_SECONDS", "120")), trust_env=False) as client:
                response = client.post(f"{GEMINI_ORIGIN}/models/{self.model}:generateContent", json=body,
                                       headers={"x-goog-api-key": self._api_key})
            check_cancelled()
            if response.status_code in {401, 403}:
                raise ModelBackendError("Gemini rejected the API key or its permissions. Ask the owner to replace or authorize the key in AI model settings.")
            if response.status_code == 429:
                raise ModelBackendError("Gemini quota or rate limit reached. Wait and retry, or ask the owner to replace the testing key.")
            if response.status_code == 404:
                raise ModelBackendError("The configured Gemini model is unavailable for this API key. Change the model ID in AI model settings.")
            if response.status_code >= 400:
                raise ModelBackendError(f"Gemini could not process this request (HTTP {response.status_code}). Check model compatibility and try a smaller request.")
            data = response.json()
            if not isinstance(data, dict) or not isinstance(data.get("candidates", []), list):
                raise ValueError("Invalid response envelope")
            candidate = (data.get("candidates") or [None])[0]
            if not isinstance(candidate, dict) or candidate.get("finishReason") != "STOP":
                raise ModelBackendError("Gemini blocked or did not finish its response. No incomplete output was accepted; try a smaller request.")
            response_content = candidate.get("content")
            if not isinstance(response_content, dict) or not isinstance(response_content.get("parts"), list):
                raise ValueError("Invalid response content")
            parts = response_content["parts"]
            if any(not isinstance(part, dict) or not isinstance(part.get("text", ""), str) for part in parts):
                raise ValueError("Invalid response parts")
            content = ''.join(part.get("text", "") for part in parts if not part.get("thought"))
            result = json.loads(content)
            if not isinstance(result, dict):
                raise ValueError("Expected an object")
            return result
        except ModelBackendError:
            raise
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            # Never propagate provider bodies, headers or credential-bearing URLs.
            raise ModelBackendError("Gemini was unreachable or returned invalid JSON. No fallback output was substituted.") from None

    def check_access(self):
        try:
            with httpx.Client(timeout=15, trust_env=False) as client:
                response = client.get(f"{GEMINI_ORIGIN}/models/{self.model}", headers={"x-goog-api-key": self._api_key})
            if response.status_code >= 400:
                raise ModelBackendError(f"Gemini key/model access check failed (HTTP {response.status_code}). Check the key restrictions and model ID.")
            metadata = response.json()
            if not isinstance(metadata, dict) or "generateContent" not in metadata.get("supportedGenerationMethods", []):
                raise ModelBackendError("This Gemini model does not support content generation.")
        except (httpx.HTTPError, ValueError, TypeError):
            raise ModelBackendError("Cannot reach Gemini to check this key/model.") from None
