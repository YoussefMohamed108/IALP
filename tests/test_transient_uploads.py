import asyncio
import io
import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.main import app
from app.database import SessionLocal
from app.models import AIJobAttachment
from app.document_ingestion import ingest_upload, remove_ingested_files


def test_transient_ingestion_creates_no_reusable_extraction_cache(monkeypatch):
    monkeypatch.delenv("IALP_RETAIN_AI_ATTACHMENTS", raising=False)
    before = set(settings.storage_dir.rglob("*.json"))
    doc = asyncio.run(ingest_upload(UploadFile(filename="temporary.txt", file=io.BytesIO(b"This is private temporary lecture evidence."))))
    try:
        assert set(settings.storage_dir.rglob("*.json")) == before
    finally:
        remove_ingested_files([doc])


@pytest.mark.parametrize("fail", [False, True])
def test_success_and_failure_remove_temporary_tool_uploads(monkeypatch, fail):
    async def infer(*args, **kwargs):
        if fail:
            raise ValueError("Test generation failure")
        return {"answer": "Coordinates project into an image."}, 1, "test"
    monkeypatch.setattr("app.routers.tools.run_tool", infer)
    monkeypatch.delenv("IALP_RETAIN_AI_ATTACHMENTS", raising=False)
    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"email": "student@ialp.local", "password": "Student123!"}).json()
        headers = {"Authorization": "Bearer " + login["token"]}
        course = client.get("/api/courses", headers=headers).json()[0]["id"]
        before = set(settings.storage_dir.rglob("*.txt"))
        response = client.post("/api/tools/tutoring-chatbot/run-with-attachments", headers=headers,
            data={"course_id": course}, files=[("files", ("temporary.txt", b"Camera coordinates project into an image.", "text/plain"))])
        assert response.status_code == (422 if fail else 200)
        assert set(settings.storage_dir.rglob("*.txt")) == before
        if not fail:
            with SessionLocal() as db:
                rows = list(db.scalars(select(AIJobAttachment).where(AIJobAttachment.job_id == response.json()["job_id"])))
                assert rows and all(not row.is_retained for row in rows)
