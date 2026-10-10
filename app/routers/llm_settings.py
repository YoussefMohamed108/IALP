import os
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field, SecretStr

from ai_services.ollama_backend import ollama_url
from ..dependencies import CurrentUser, DB
from ..llm_preferences import get_llm_preference
from ..models import LLMPreference, CloudAISettings, AuditLog, Role, User
from ..dependencies import require_roles
from ..cloud_ai import gemini_configuration, public_gemini_settings, can_manage_gemini, encryption_cipher
from ai_services.gemini_backend import GeminiBackend
from ai_services.gpu_backend import ModelBackendError
from ..rate_limit import reject_if_limited

router = APIRouter(prefix="/api/llm", tags=["model settings"])


class LLMSelection(BaseModel):
    provider: Literal["qwen", "ollama"]
    model: str = Field(default="", max_length=200, pattern=r"^[A-Za-z0-9._:/-]*$")


async def installed_models() -> list[str]:
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            response = await client.get(f"{ollama_url()}/api/tags")
            response.raise_for_status()
            return sorted({entry["name"] for entry in response.json()["models"]})
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(503, "Cannot connect to Ollama. Start Ollama, install a text/chat model, then refresh the model list.") from error


@router.get("/settings")
def read_settings(user: CurrentUser, db: DB):
    return get_llm_preference(user, db)


@router.get("/models")
async def list_models(user: CurrentUser):
    return {"models": await installed_models()}


@router.put("/settings")
async def save_settings(selection: LLMSelection, user: CurrentUser, db: DB):
    owner = can_manage_gemini(user)
    configuration = gemini_configuration(db)
    if configuration.enabled and not owner:
        raise HTTPException(409, "The administrator manages Gemini for all accounts. Per-account local models are disabled while Gemini is enabled.")
    if os.getenv("IALP_LOCAL_TEXT_MODEL", "").strip() and not owner:
        raise HTTPException(409, "This local build uses fixed AI models. Model selection is available again when the fixed-model setting is removed.")
    if selection.provider == "ollama":
        if not selection.model or selection.model not in await installed_models():
            raise HTTPException(400, "Choose a model installed in Ollama. Refresh the model list after downloading it.")
    record = db.get(LLMPreference, user.id) or LLMPreference(user_id=user.id)
    record.provider = selection.provider
    record.model = selection.model if selection.provider == "ollama" else ""
    db.add(record)
    if owner:
        # Pause the shared provider only after local selection validates. Keep
        # its encrypted key and model IDs so enabling Gemini is reversible.
        cloud = db.get(CloudAISettings, 1) or CloudAISettings(
            id=1, text_model=configuration.text_model, vision_model=configuration.vision_model)
        cloud.enabled = False
        cloud.updated_by_id = user.id
        db.add(cloud)
        db.add(AuditLog(actor_id=user.id, action="ai.provider.update", target_type="cloud_ai_settings", target_id="1",
                        details={"provider": record.provider, "model": record.model, "gemini_enabled": False, "key_changed": False}))
    db.commit()
    return get_llm_preference(user, db)


class GeminiSettingsInput(BaseModel):
    text_model: str = Field(default="gemini-3.5-flash", pattern=r"^gemini-[A-Za-z0-9._-]{1,90}$")
    vision_model: str = Field(default="gemini-3.5-flash", pattern=r"^gemini-[A-Za-z0-9._-]{1,90}$")
    api_key: SecretStr | None = None


@router.get("/cloud-settings")
def read_cloud_settings(user: CurrentUser, db: DB):
    return public_gemini_settings(user, db)


def require_key_owner(user):
    if not can_manage_gemini(user):
        raise HTTPException(403, "Only the private administrator account can manage provider keys. Public demo accounts cannot change them.")


@router.put("/cloud-settings")
def save_cloud_settings(selection: GeminiSettingsInput, db: DB, actor: User = Depends(require_roles(Role.ADMIN))):
    require_key_owner(actor)
    record = db.get(CloudAISettings, 1) or CloudAISettings(id=1)
    key = selection.api_key.get_secret_value().strip() if selection.api_key else ""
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
    record.updated_by_id = actor.id
    db.add(record)
    db.add(AuditLog(actor_id=actor.id, action="ai.provider.update", target_type="cloud_ai_settings", target_id="1",
                    details={"provider": "gemini", "text_model": record.text_model, "vision_model": record.vision_model,
                             "key_changed": bool(key)}))
    db.commit()
    return public_gemini_settings(actor, db)


@router.post("/cloud-settings/test")
def test_cloud_settings(db: DB, actor: User = Depends(require_roles(Role.ADMIN))):
    require_key_owner(actor)
    reject_if_limited(f"gemini-key-check:{actor.id}", limit=5, window_seconds=60)
    configuration = gemini_configuration(db)
    try:
        key = configuration.api_key()
        for model in dict.fromkeys([configuration.text_model, configuration.vision_model]):
            GeminiBackend(model, key).check_access()
    except (ValueError, ModelBackendError) as error:
        raise HTTPException(502, str(error)) from None
    return {"status": "accessible", "notice": "Gemini key and model metadata are accessible. Generation quota and output quality still depend on the provider."}
