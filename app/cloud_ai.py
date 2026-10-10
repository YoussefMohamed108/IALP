"""Server-only Gemini configuration and encrypted, hot-reloadable key storage."""
from dataclasses import dataclass, field
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.exc import OperationalError, ProgrammingError

from .config import settings
from .database import SessionLocal
from .models import CloudAISettings

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"


@dataclass(frozen=True)
class GeminiConfiguration:
    enabled: bool = False
    text_model: str = DEFAULT_GEMINI_MODEL
    vision_model: str = DEFAULT_GEMINI_MODEL
    encrypted_key: str | None = field(default=None, repr=False)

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
    if db is None:
        with SessionLocal() as session:
            return gemini_configuration(session)
    try:
        record = db.get(CloudAISettings, 1)
    except (OperationalError, ProgrammingError):
        # Before startup initializes the new table, environment configuration
        # still works. An explicit cloud selection never falls back to Qwen.
        record = None
    if isinstance(record, CloudAISettings):
        return GeminiConfiguration(record.enabled, record.text_model, record.vision_model, record.api_key_encrypted)
    return GeminiConfiguration(
        enabled=os.getenv("IALP_LLM_PROVIDER", "").lower() == "gemini",
        text_model=os.getenv("IALP_GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
        vision_model=os.getenv("IALP_GEMINI_VISION_MODEL", os.getenv("IALP_GEMINI_MODEL", DEFAULT_GEMINI_MODEL)),
    )


def key_owner_email():
    return os.getenv("IALP_AI_SETTINGS_OWNER_EMAIL", os.getenv("IALP_BOOTSTRAP_EMAIL", "owner@ialp.local")).strip().lower()


def can_manage_gemini(user):
    from .models import Role
    return user.role == Role.ADMIN and (not settings.public_mode or user.email == key_owner_email())


def public_gemini_settings(user, db):
    config = gemini_configuration(db)
    return {"enabled": config.enabled, "text_model": config.text_model, "vision_model": config.vision_model,
            "key_configured": config.configured, "can_manage": can_manage_gemini(user),
            "key_source": "saved" if config.encrypted_key else "environment" if config.configured else "none"}
