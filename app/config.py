from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def default_database_url() -> str:
    if getattr(sys, "frozen", False):
        data_root = Path(os.getenv("LOCALAPPDATA", Path.home())) / "IALP"
        data_root.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(data_root / 'ialp.db').as_posix()}"
    return f"sqlite:///{(BASE_DIR / 'ialp.db').as_posix()}"


@dataclass(frozen=True)
class Settings:
    app_name: str = "IALP"
    public_mode: bool = os.getenv("IALP_PUBLIC_MODE", "0") == "1"
    database_url: str = os.getenv("IALP_DATABASE_URL", default_database_url())
    model_mode: str = os.getenv("IALP_MODEL_MODE", "mock")
    model_timeout_seconds: float = float(os.getenv("IALP_MODEL_TIMEOUT_SECONDS", "120"))
    session_hours: int = int(os.getenv("IALP_SESSION_HOURS", "12"))
    host: str = os.getenv("IALP_HOST", "127.0.0.1")
    port: int = int(os.getenv("IALP_PORT", "8765"))
    max_upload_mb: int = int(os.getenv("IALP_MAX_UPLOAD_MB", "25"))
    max_tool_attachments: int = int(os.getenv("IALP_MAX_TOOL_ATTACHMENTS", "5"))
    max_extracted_characters: int = int(os.getenv("IALP_MAX_EXTRACTED_CHARACTERS", "250000"))

    @property
    def storage_dir(self) -> Path:
        configured = os.getenv("IALP_STORAGE_DIR")
        if not configured and os.getenv("IALP_DEPLOYMENT_ROLE", "").lower() == "light":
            configured = "/tmp/ialp-cache"  # Vercel Functions can only write to /tmp.
        if configured:
            uploads = Path(configured)
        else:
            root = (Path(os.getenv("LOCALAPPDATA", Path.home())) / "IALP") if getattr(sys, "frozen", False) else (BASE_DIR / "data")
            uploads = root / "uploads"
        uploads.mkdir(parents=True, exist_ok=True)
        return uploads


settings = Settings()
