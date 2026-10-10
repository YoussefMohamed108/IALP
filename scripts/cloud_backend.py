"""Headless, single-worker cloud API. Never starts Qwen, Ollama or desktop UI."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def validate_environment():
    if os.getenv("IALP_CLOUD_MODE") != "1" or os.getenv("IALP_PUBLIC_MODE") != "1":
        raise RuntimeError("Cloud startup requires explicit cloud/public mode; refusing local demo seeding on a public backend.")
    required = ("IALP_DATABASE_URL", "SUPABASE_URL", "SUPABASE_SECRET_KEY", "IALP_SETTINGS_ENCRYPTION_KEY")
    if any(not os.getenv(name) for name in required):
        raise RuntimeError("Missing cloud secrets; configure the database, private storage and encryption key in the hosting dashboard.")
    if not os.environ["IALP_DATABASE_URL"].startswith("postgresql+psycopg://"):
        raise RuntimeError("Cloud startup requires a PostgreSQL database; refusing an ephemeral SQLite database.")
    from urllib.parse import urlsplit, parse_qs
    query = parse_qs(urlsplit(os.environ["IALP_DATABASE_URL"]).query)
    if query.get("sslmode", [""])[0] not in {"require", "verify-ca", "verify-full"}:
        raise RuntimeError("Cloud database connections require TLS (sslmode=require or certificate verification).")
    if os.getenv("IALP_LLM_PROVIDER") != "gemini" or os.getenv("IALP_STORAGE_PROVIDER") != "supabase":
        raise RuntimeError("Cloud startup requires Gemini and Supabase private storage.")
    if os.getenv("IALP_DATABASE_SCHEMA") != "ialp":
        raise RuntimeError("Use the private ialp database schema for cloud deployment.")
    from app.cloud_ai import encryption_cipher
    from app.cloud_storage import _connection
    encryption_cipher()
    _connection()


def main():
    validate_environment()
    # Uvicorn lifespan validates/seeds the private owner before accepting requests.
    # Queue admission and cancellation are process-local: exactly one worker.
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")), workers=1,
                proxy_headers=True, forwarded_allow_ips=os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1"))


if __name__ == "__main__":
    main()
