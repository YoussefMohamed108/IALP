import os
import asyncio
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, SecretStr

from ai_services.ollama_backend import ollama_url
from ai_services.llamacpp_backend import llamacpp_enabled, llamacpp_model, server_status
from ..dependencies import CurrentUser, DB
from ..llm_preferences import get_llm_preference
from ..models import LLMPreference, AuditLog
from ..cloud_ai import gemini_configuration, public_gemini_settings, can_manage_gemini, encryption_cipher, settings_record
from ai_services.gemini_backend import GeminiBackend, discover_models
from ai_services.generation_common import ModelBackendError
from ..rate_limit import reject_if_limited

router = APIRouter(prefix="/api/llm", tags=["model settings"])


class VisionSelection(BaseModel):
    # Omission preserves existing settings for older clients.
    vision_provider: Literal["auto", "gemini", "ollama", "off"] | None = None
    local_vision_model: str | None = Field(default=None, max_length=200, pattern=r"^[A-Za-z0-9._:/-]*$")


class LLMSelection(VisionSelection):
    provider: Literal["qwen", "ollama"]
    model: str = Field(default="", max_length=200, pattern=r"^[A-Za-z0-9._:/-]*$")
    vision_model: str | None = Field(default=None, pattern=r"^gemini-[A-Za-z0-9._-]{1,90}$")


async def installed_models() -> list[str]:
    if llamacpp_enabled():
        return [llamacpp_model()]
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            response = await client.get(f"{ollama_url()}/api/tags")
            response.raise_for_status()
            return sorted({entry["name"] for entry in response.json()["models"]})
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(503, "Cannot connect to Ollama. Start Ollama, install a text/chat model, then refresh the model list.") from error


async def is_local_vision_model(client, model):
    if llamacpp_enabled():
        ready, _, vision = await asyncio.to_thread(server_status)
        return model == llamacpp_model() and ready and vision
    response = await client.post(f"{ollama_url()}/api/show", json={"model": model})
    response.raise_for_status()
    metadata = response.json()
    # Cloud-backed Ollama models are not PC-local processing.
    return ("vision" in metadata.get("capabilities", []) and not metadata.get("remote_host")
            and not metadata.get("remote_model") and not model.endswith("-cloud"))


async def validate_vision_selection(selection, configuration, *, key_available=False):
    provider = selection.vision_provider if selection.vision_provider is not None else configuration.vision_provider
    model = selection.local_vision_model if selection.local_vision_model is not None else configuration.local_vision_model
    if selection.vision_provider is None and selection.local_vision_model is None:
        return provider, model
    if provider == "gemini" and not (configuration.configured or key_available):
        raise HTTPException(400, "Configure a Gemini API key before choosing Gemini for vision.")
    if provider == "ollama":
        model = model or configuration.effective_local_vision_model
        if model not in await installed_models():
            raise HTTPException(400, "Choose an installed local vision model, then refresh the vision model list.")
        try:
            async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
                supported = await is_local_vision_model(client, model)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise HTTPException(503, "Could not verify the local vision model. Start Ollama on the backend PC and refresh.") from None
        if not supported:
            raise HTTPException(400, "Choose a PC-local model with vision capability. Text-only and Ollama cloud models cannot read images locally.")
    return provider, model


@router.get("/settings")
def read_settings(user: CurrentUser, db: DB):
    return get_llm_preference(user, db)


@router.get("/models")
async def list_models(user: CurrentUser):
    return {"models": await installed_models()}


@router.get("/vision-models")
async def list_vision_models(user: CurrentUser):
    models = await installed_models()
    semaphore = asyncio.Semaphore(4)
    async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
        async def inspect_model(model):
            async with semaphore:
                try:
                    return model if await is_local_vision_model(client, model) else None
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    return None
        found = await asyncio.gather(*(inspect_model(model) for model in models))
    return {"models": [model for model in found if model]}


@router.put("/settings")
async def save_settings(selection: LLMSelection, user: CurrentUser, db: DB):
    owner = can_manage_gemini(user)
    configuration = gemini_configuration(db)
    if not owner and any(value is not None for value in (selection.vision_provider, selection.local_vision_model, selection.vision_model)):
        raise HTTPException(403, "Only the private owner can change shared vision models.")
    if configuration.enabled and not owner:
        raise HTTPException(409, "The administrator manages Gemini for all accounts. Per-account local models are disabled while Gemini is enabled.")
    if os.getenv("IALP_LOCAL_TEXT_MODEL", "").strip() and not owner:
        raise HTTPException(409, "This local build uses fixed AI models. Model selection is available again when the fixed-model setting is removed.")
    if selection.provider == "ollama":
        if not selection.model or selection.model not in await installed_models():
            raise HTTPException(400, "Choose a model installed in Ollama. Refresh the model list after downloading it.")
    vision_provider, local_vision_model = await validate_vision_selection(selection, configuration)
    record = db.get(LLMPreference, user.id) or LLMPreference(user_id=user.id)
    record.provider = selection.provider
    record.model = selection.model if selection.provider == "ollama" else ""
    db.add(record)
    if owner:
        # Pause the shared provider only after local selection validates. Keep
        # its encrypted key and model IDs so enabling Gemini is reversible.
        cloud = settings_record(db, user, configuration)
        cloud.enabled = False
        cloud.vision_provider = vision_provider
        cloud.local_vision_model = local_vision_model
        if selection.vision_model is not None:
            cloud.vision_model = selection.vision_model
        cloud.updated_by_id = user.id
        db.add(cloud)
        db.add(AuditLog(actor_id=user.id, action="ai.provider.update", target_type="cloud_ai_settings", target_id="1",
                        details={"provider": record.provider, "model": record.model, "gemini_enabled": False,
                                 "vision_provider": vision_provider, "local_vision_model": local_vision_model, "key_changed": False}))
    db.commit()
    return get_llm_preference(user, db)


class GeminiSettingsInput(VisionSelection):
    text_model: str = Field(default="gemini-3.5-flash", pattern=r"^gemini-[A-Za-z0-9._-]{1,90}$")
    vision_model: str = Field(default="gemini-3.5-flash", pattern=r"^gemini-[A-Za-z0-9._-]{1,90}$")
    api_key: SecretStr | None = None


@router.get("/cloud-settings")
def read_cloud_settings(user: CurrentUser, db: DB):
    return public_gemini_settings(user, db)


def require_key_owner(user):
    if not can_manage_gemini(user):
        raise HTTPException(403, "Only the private administrator account can manage provider keys. Public demo accounts cannot change them.")


class ModelDiscoveryInput(BaseModel):
    api_key: SecretStr | None = None


@router.post("/cloud-settings/models")
def discover_cloud_models(selection: ModelDiscoveryInput, user: CurrentUser, db: DB):
    require_key_owner(user)
    reject_if_limited(f"gemini-model-discovery:{user.id}", limit=10, window_seconds=60)
    try:
        key = selection.api_key.get_secret_value().strip() if selection.api_key else gemini_configuration(db).api_key()
        if not key or not 10 <= len(key) <= 500 or any(c.isspace() for c in key):
            raise HTTPException(400, "Enter a valid Gemini API key, or save one before refreshing models.")
        return {"models": discover_models(key), "notice": "Models reported by Google for this key. Generation quota, JSON output and image compatibility still need testing."}
    except (ValueError, ModelBackendError) as error:
        raise HTTPException(502, str(error)) from None


@router.put("/cloud-settings")
async def save_cloud_settings(selection: GeminiSettingsInput, db: DB, actor: CurrentUser):
    require_key_owner(actor)
    key = selection.api_key.get_secret_value().strip() if selection.api_key else ""
    configuration = gemini_configuration(db)
    record = settings_record(db, actor, configuration)
    vision_provider, local_vision_model = await validate_vision_selection(selection, configuration, key_available=bool(key))
    try:
        if key:
            if not 10 <= len(key) <= 500 or any(c.isspace() for c in key):
                raise HTTPException(400, "Enter a valid Gemini API key without whitespace.")
            record.api_key_encrypted = encryption_cipher().encrypt(key.encode()).decode()
        if not record.api_key_encrypted and not os.getenv("GEMINI_API_KEY"):
            raise HTTPException(400, "Add a Gemini API key before enabling cloud generation.")
    except ValueError as error:
        raise HTTPException(503, str(error)) from None
    record.enabled = True
    record.text_model = selection.text_model
    record.vision_model = selection.vision_model
    record.vision_provider = vision_provider
    record.local_vision_model = local_vision_model
    record.updated_by_id = actor.id
    db.add(record)
    db.add(AuditLog(actor_id=actor.id, action="ai.provider.update", target_type="cloud_ai_settings", target_id="1",
                    details={"provider": "gemini", "text_model": record.text_model, "vision_model": record.vision_model,
                             "vision_provider": vision_provider, "local_vision_model": local_vision_model,
                             "key_changed": bool(key)}))
    db.commit()
    return public_gemini_settings(actor, db)


@router.post("/cloud-settings/test")
def test_cloud_settings(db: DB, actor: CurrentUser):
    require_key_owner(actor)
    reject_if_limited(f"gemini-key-check:{actor.id}", limit=5, window_seconds=60)
    configuration = gemini_configuration(db)
    try:
        key = configuration.api_key()
        models = ([configuration.text_model] if configuration.enabled else [])
        if configuration.effective_vision_provider == "gemini":
            models.append(configuration.vision_model)
        for model in dict.fromkeys(models):
            GeminiBackend(model, key).check_access()
    except (ValueError, ModelBackendError) as error:
        raise HTTPException(502, str(error)) from None
    return {"status": "accessible", "notice": "Gemini key and model metadata are accessible. Generation quota and output quality still depend on the provider."}
