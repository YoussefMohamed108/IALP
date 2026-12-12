"""Server-only Gemini configuration and encrypted, hot-reloadable key storage."""
from dataclasses import dataclass, field
from contextvars import ContextVar
import os
import sys

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.exc import OperationalError, ProgrammingError

from .config import settings
from .database import SessionLocal
from .models import CloudAISettings, PersonalAISettings

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
model_user_id = ContextVar("model_user_id", default=None)


def personal_mode():
    return not settings.public_mode and os.getenv("IALP_PERSONAL_MODE", "1" if getattr(sys, "frozen", False) else "0") == "1"


def settings_record(db, user, configuration):
    if personal_mode():
        record = db.get(PersonalAISettings, user.id) or PersonalAISettings(user_id=user.id)
    else:
        record = db.get(CloudAISettings, 1) or CloudAISettings(id=1)
    if record not in db:
        record.text_model, record.vision_model = configuration.text_model, configuration.vision_model
        record.vision_provider, record.local_vision_model = configuration.vision_provider, configuration.local_vision_model
    return record


@dataclass(frozen=True)
class GeminiConfiguration:
    enabled: bool = False
    text_model: str = DEFAULT_GEMINI_MODEL
    vision_model: str = DEFAULT_GEMINI_MODEL
    encrypted_key: str | None = field(default=None, repr=False)
    vision_provider: str = "auto"
    local_vision_model: str = ""

    @property
    def effective_vision_provider(self):
        if self.vision_provider != "auto":
            return self.vision_provider
        return "gemini" if self.enabled else os.getenv("IALP_VISION_PROVIDER", "ollama").lower()

    @property
    def effective_local_vision_model(self):
        return self.local_vision_model or os.getenv("IALP_VISION_MODEL", "qwen3-vl:4b")

    @property
    def configured(self):
        return bool(self.encrypted_key or os.getenv("GEMINI_API_KEY"))

    def api_key(self):
        if self.encrypted_key:
            try:
                return encryption_cipher().decrypt(self.encrypted_key.encode()).decode()
            except InvalidToken:
                raise ValueError("The saved Gemini key cannot be decrypted. Restore IALP_SETTINGS_ENCRYPTION_KEY or save a replacement key.") from None
        key = os.getenv("GEMINI_API_KEY", "").strip()
        if not key:
            raise ValueError("Gemini is selected but no API key is configured. The owner can add one in AI model settings.")
        return key


def encryption_cipher():
    key = os.getenv("IALP_SETTINGS_ENCRYPTION_KEY", "").strip()
    if not key:
        if os.getenv("IALP_CLOUD_MODE") == "1" or settings.public_mode:
            raise ValueError("Set a stable IALP_SETTINGS_ENCRYPTION_KEY in the backend secret manager before saving API keys.")
        # Only local development may use a persisted private key file.
        target = settings.storage_dir.parent / "private" / "model-settings.key"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            try:
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(Fernet.generate_key())
            except FileExistsError:
                pass
        key = target.read_text(encoding="ascii").strip()
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError):
        raise ValueError("IALP_SETTINGS_ENCRYPTION_KEY must be a valid Fernet key; do not replace it after keys have been saved.") from None


def gemini_configuration(db=None):
    from .deployment_role import is_ai
    if is_ai():
        # Hosted website: only the PC's local model is used. Saved cloud keys are ignored.
        return GeminiConfiguration(enabled=False)
    if db is None:
        with SessionLocal() as session:
            return gemini_configuration(session)
    try:
        ident = model_user_id.get()
        record = db.get(PersonalAISettings, ident) if personal_mode() and ident is not None else None if personal_mode() else db.get(CloudAISettings, 1)
    except (OperationalError, ProgrammingError):
        # Before startup initializes the new table, environment configuration
        # still works. An explicit cloud selection never falls back to Qwen.
        record = None
    if isinstance(record, (CloudAISettings, PersonalAISettings)):
        return GeminiConfiguration(record.enabled, record.text_model, record.vision_model, record.api_key_encrypted,
                                   record.vision_provider, record.local_vision_model)
    if personal_mode():
        return GeminiConfiguration(enabled=False, vision_provider="ollama", local_vision_model=os.getenv("IALP_VISION_MODEL", "qwen3.5:4b"))
    return GeminiConfiguration(
        enabled=os.getenv("IALP_LLM_PROVIDER", "").lower() == "gemini",
        text_model=os.getenv("IALP_GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
        vision_model=os.getenv("IALP_GEMINI_VISION_MODEL", os.getenv("IALP_GEMINI_MODEL", DEFAULT_GEMINI_MODEL)),
    )


def key_owner_email():
    return os.getenv("IALP_AI_SETTINGS_OWNER_EMAIL", os.getenv("IALP_BOOTSTRAP_EMAIL", "owner@ialp.local")).strip().lower()


def can_manage_gemini(user):
    from .models import Role
    if personal_mode():
        return True
    return user.role == Role.ADMIN and (not settings.public_mode or user.email == key_owner_email())


def public_gemini_settings(user, db):
    config = gemini_configuration(db)
    return {"enabled": config.enabled, "text_model": config.text_model, "vision_model": config.vision_model,
            "personal_mode": personal_mode(),
            "vision_provider": config.effective_vision_provider, "local_vision_model": config.effective_local_vision_model,
            "key_configured": config.configured, "can_manage": can_manage_gemini(user),
            "key_source": "saved" if config.encrypted_key else "environment" if config.configured else "none"}
