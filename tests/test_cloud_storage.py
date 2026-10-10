import asyncio
from contextlib import contextmanager
import hashlib
from io import BytesIO

import httpx
import pytest
from fastapi import HTTPException, UploadFile
from app import cloud_storage
from app.document_ingestion import store_upload

SECRET = "sb_secret_fake-testing-value-only"


@pytest.fixture
def storage(tmp_path, monkeypatch):
    monkeypatch.setenv("IALP_STORAGE_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("IALP_STORAGE_PROVIDER", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://test-project.supabase.co")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", SECRET)
    return tmp_path / "uploads"


def test_streamed_upload_is_persisted_privately(storage, monkeypatch):
    calls = []
    def post(_client, url, **kwargs):
        calls.append((url, kwargs["headers"], b"".join(kwargs["content"])))
        return httpx.Response(200)
    monkeypatch.setattr(httpx.Client, "post", post)
    upload = UploadFile(filename="lecture.txt", file=BytesIO(b"Camera lecture"))
    saved = asyncio.run(store_upload(upload, allowed_extensions={".txt"}, unsupported_detail="unsupported"))
    assert saved.target.read_bytes() == b"Camera lecture"
    assert calls[0][2] == b"Camera lecture"
    assert calls[0][1]["apikey"] == SECRET
    assert "Authorization" not in calls[0][1]
    assert SECRET not in calls[0][0]
    assert "/public/" not in calls[0][0]


def test_pending_queue_attachments_are_not_persisted(storage, monkeypatch):
    def unexpected(*_args, **_kwargs):
        pytest.fail("Transient queue upload should not call Supabase")
    monkeypatch.setattr(httpx.Client, "post", unexpected)
    upload = UploadFile(filename="lecture.txt", file=BytesIO(b"Camera lecture"))
    saved = asyncio.run(store_upload(upload, subdirectory="web_pending", allowed_extensions={".txt"}, unsupported_detail="unsupported"))
    assert saved.target.is_file()


def test_failed_remote_upload_is_not_reported_as_saved(storage, monkeypatch):
    monkeypatch.setattr(httpx.Client, "post", lambda *args, **kwargs: httpx.Response(403, text=SECRET))
    with pytest.raises(HTTPException) as error:
        asyncio.run(store_upload(UploadFile(filename="lecture.txt", file=BytesIO(b"lecture")), allowed_extensions={".txt"}, unsupported_detail="unsupported"))
    assert SECRET not in error.value.detail
    assert not list(storage.glob("*.txt"))


def test_missing_local_cache_is_restored_with_integrity_check(storage, monkeypatch):
    calls = []
    @contextmanager
    def stream(_client, method, url, **kwargs):
        calls.append((method, url, kwargs))
        yield httpx.Response(200, content=b"Camera lecture", request=httpx.Request(method, url))
    monkeypatch.setattr(httpx.Client, "stream", stream)
    digest = hashlib.sha256(b"Camera lecture").hexdigest()
    target = cloud_storage.restore_upload("ai_attachments/lecture.txt", digest)
    assert target.read_bytes() == b"Camera lecture"
    assert "/object/authenticated/ialp-files/" in calls[0][1]
    assert calls[0][2]["headers"] == {"apikey": SECRET}
    cloud_storage.restore_upload("ai_attachments/lecture.txt", digest)
    assert len(calls) == 1


def test_bad_checksum_does_not_cache_corrupt_remote_file(storage, monkeypatch):
    @contextmanager
    def stream(_client, method, url, **kwargs):
        yield httpx.Response(200, content=b"corrupt", request=httpx.Request(method, url))
    monkeypatch.setattr(httpx.Client, "stream", stream)
    with pytest.raises(HTTPException, match="integrity"):
        cloud_storage.restore_upload("lecture.txt", "wrong")
    assert not list(storage.iterdir())


@pytest.mark.parametrize("key", ["../secret", "/secret", "a/../../secret", "a\\secret", "a//secret"])
def test_cache_path_traversal_is_rejected(storage, key):
    with pytest.raises(HTTPException):
        cloud_storage.restore_upload(key)


def test_cleanup_deletes_private_object_without_public_url(storage, monkeypatch):
    calls = []
    monkeypatch.setattr(httpx.Client, "request", lambda _client, method, url, **kwargs:
                        calls.append((method, url, kwargs)) or httpx.Response(200))
    cloud_storage.discard_upload("ai_attachments/lecture.txt")
    assert calls[0][0] == "DELETE"
    assert calls[0][2]["json"] == {"prefixes": ["ai_attachments/lecture.txt"]}


def test_cloud_db_config_disables_prepared_statements_and_validates_schema(monkeypatch):
    from app.database import connection_options
    monkeypatch.setenv("IALP_DATABASE_SCHEMA", "ialp")
    options = connection_options("postgresql+psycopg://user:password@host:5432/postgres")
    assert options["prepare_threshold"] is None
    assert "ialp" in options["options"]
    monkeypatch.setenv("IALP_DATABASE_SCHEMA", "ialp;drop schema public")
    with pytest.raises(ValueError):
        connection_options("postgresql+psycopg://host/postgres")


@pytest.mark.parametrize("tool", ["dropout-predictor", "plagiarism-detector", "engagement-detector"])
def test_cloud_does_not_substitute_unconnected_trained_models(monkeypatch, tool):
    from app.model_gateway import run_tool, TOOL_MAP
    monkeypatch.setenv("IALP_CLOUD_MODE", "1")
    monkeypatch.delenv(TOOL_MAP[tool].endpoint_env, raising=False)
    with pytest.raises(HTTPException, match="No substitute"):
        asyncio.run(run_tool(tool, {}))


def test_cloud_startup_refuses_local_demo_mode(monkeypatch):
    from scripts.cloud_backend import validate_environment
    monkeypatch.setenv("IALP_CLOUD_MODE", "1")
    monkeypatch.setenv("IALP_PUBLIC_MODE", "0")
    with pytest.raises(RuntimeError, match="refusing local demo seeding"):
        validate_environment()


def test_cloud_startup_refuses_plaintext_postgres(storage, monkeypatch):
    from scripts.cloud_backend import validate_environment
    monkeypatch.setenv("IALP_CLOUD_MODE", "1")
    monkeypatch.setenv("IALP_PUBLIC_MODE", "1")
    monkeypatch.setenv("IALP_DATABASE_URL", "postgresql+psycopg://user:fake-password@host/postgres")
    monkeypatch.setenv("IALP_SETTINGS_ENCRYPTION_KEY", "fake-encryption")
    with pytest.raises(RuntimeError, match="require TLS"):
        validate_environment()


def test_cloud_startup_accepts_explicit_secure_configuration(storage, monkeypatch):
    from cryptography.fernet import Fernet
    from scripts.cloud_backend import validate_environment
    monkeypatch.setenv("IALP_CLOUD_MODE", "1")
    monkeypatch.setenv("IALP_PUBLIC_MODE", "1")
    monkeypatch.setenv("IALP_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("IALP_DATABASE_SCHEMA", "ialp")
    monkeypatch.setenv("IALP_DATABASE_URL", "postgresql+psycopg://user:fake-password@host/postgres?sslmode=require")
    monkeypatch.setenv("IALP_SETTINGS_ENCRYPTION_KEY", Fernet.generate_key().decode())
    validate_environment()  # Does not connect to external services or seed any data.
