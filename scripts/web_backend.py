"""Dedicated PC-hosted website backend, separate from desktop data and UI."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    private = ROOT / "deployment/private"
    private.mkdir(parents=True, exist_ok=True)
    # Existing PC website installs can use the key editor too. Persist a stable
    # server-side cipher key separately from SQLite, never in the Vercel bundle.
    # Cloud hosts must inject their own stable encryption secret instead.
    if not os.getenv("IALP_SETTINGS_ENCRYPTION_KEY"):
        from cryptography.fernet import Fernet
        key_path = private / "model-settings.key"
        if not key_path.exists():
            try:
                descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, "wb") as stream:
                    stream.write(Fernet.generate_key())
            except FileExistsError:
                pass
        os.environ["IALP_SETTINGS_ENCRYPTION_KEY"] = key_path.read_text(encoding="ascii").strip()
    configuration_path = private / "web-settings.json"
    configuration = json.loads(configuration_path.read_text(encoding="utf-8")) if configuration_path.exists() else {}
    credentials_path = private / "owner-login.json"
    if credentials_path.exists():
        credentials = json.loads(credentials_path.read_text(encoding="utf-8"))
    else:
        credentials = {"email": "owner@ialp.local", "password": secrets.token_urlsafe(32)}
        with credentials_path.open("x", encoding="utf-8") as stream:
            json.dump(credentials, stream, indent=2)
    os.environ.update({
        "IALP_PUBLIC_MODE": "1", "IALP_HOST": "127.0.0.1", "IALP_PORT": "8876",
        "IALP_DEMO_ACCESS": "1" if configuration.get("demo_access") is True else "0",
        "IALP_DATABASE_URL": f"sqlite:///{(private / 'website.db').as_posix()}",
        "IALP_STORAGE_DIR": str(private / "uploads"),
        "IALP_BOOTSTRAP_EMAIL": credentials["email"], "IALP_BOOTSTRAP_PASSWORD": credentials["password"],
        "IALP_MODEL_MODE": "service", "IALP_PROJECT_ROOT": str(ROOT),
        "IALP_AUTO_KNOWLEDGE": "0", "KNOWLEDGE_SERVICE_URL": "http://127.0.0.1:8029",
        "IALP_VECTOR_STORE_DIR": str(private / "vector_store"),
    })
    os.environ.pop("IALP_REDIS_URL", None)  # Desktop course-cache IDs must not be shared.
    # Reuse the installed local models; no GPU files or credentials go to Vercel.
    import desktop
    desktop.configure_local_models()
    from app.seed import initialize_database
    initialize_database()  # Fail closed before opening a listening socket.
    class WebsiteServices(desktop.BackgroundServices):
        def run(self):
            super().run()
            if not self.stopped.is_set():
                # Course IDs may overlap between the two databases. Never reuse
                # the desktop's course-index process or its on-disk vector store.
                sidecar = desktop.LocalSidecar("IALP_AUTO_WEB_KNOWLEDGE", "KNOWLEDGE_SERVICE_URL",
                    "http://127.0.0.1:8029", "ai_services.knowledge_service:app", 8029, "web-knowledge", 45)
                desktop._start_local_sidecar(desktop.discover_service_runtime(ROOT, "knowledge_service.py",
                    "data/models/originality/all-MiniLM-L6-v2/config.json"), sidecar, on_spawn=self.track)

    services = WebsiteServices()
    services.start()
    try:
        desktop.serve()
    finally:
        services.close()


if __name__ == "__main__":
    main()
