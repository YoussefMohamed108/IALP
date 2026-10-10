from __future__ import annotations

import os
from pathlib import Path
import time

import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .metrics import ServiceMetrics


PROJECT_ROOT = Path(__file__).resolve().parents[1]
STORE_DIR = Path(os.getenv("IALP_VECTOR_STORE_DIR", PROJECT_ROOT / "data" / "vector_store"))
MODEL_PATH = Path(os.getenv("IALP_EMBEDDING_MODEL", PROJECT_ROOT / "data" / "models" / "originality" / "all-MiniLM-L6-v2"))
MODEL_NAME = str(MODEL_PATH) if MODEL_PATH.is_dir() else "sentence-transformers/all-MiniLM-L6-v2"
embedding_function = SentenceTransformerEmbeddingFunction(model_name=MODEL_NAME, device=os.getenv("IALP_KNOWLEDGE_DEVICE", "cpu"), normalize_embeddings=True)
client = chromadb.PersistentClient(path=str(STORE_DIR))


class ChunkInput(BaseModel):
    id: int = Field(ge=1)
    document_id: int = Field(ge=1)
    document_name: str = Field(min_length=1, max_length=255)
    text: str = Field(min_length=1, max_length=10_000)
    topic: str | None = Field(default=None, max_length=160)
    bloom: str | None = Field(default=None, max_length=32)


class IngestRequest(BaseModel):
    course_id: int = Field(ge=1)
    chunks: list[ChunkInput] = Field(min_length=1, max_length=5_000)


class SearchRequest(BaseModel):
    course_id: int = Field(ge=1)
    query: str = Field(min_length=2, max_length=4_000)
    limit: int = Field(default=8, ge=1, le=30)


def collection(course_id: int):
    return client.get_or_create_collection(name=f"course_{course_id}", embedding_function=embedding_function, metadata={"hnsw:space": "cosine"})


app = FastAPI(title="IALP Knowledge Ingestion and Vector Retrieval", version="1.0.0")
metrics = ServiceMetrics("knowledge-service")


@app.get("/health")
def health() -> dict:
    return {"status": "healthy", "module": "knowledge-service", "model_version": "minilm-chroma-1.0.0", "collections": client.count_collections()}


@app.post("/ingest")
def ingest(request: IngestRequest) -> dict:
    started = time.perf_counter()
    try:
        target = collection(request.course_id)
        target.upsert(
            ids=[f"chunk_{chunk.id}" for chunk in request.chunks],
            documents=[chunk.text for chunk in request.chunks],
            metadatas=[{"chunk_id": chunk.id, "document_id": chunk.document_id, "document_name": chunk.document_name, "topic": chunk.topic or "", "bloom": chunk.bloom or ""} for chunk in request.chunks],
        )
        return {"status": "ready", "indexed": len(request.chunks), "model_version": "minilm-chroma-1.0.0"}
    except (ValueError, RuntimeError) as error:
        raise HTTPException(status_code=422, detail="Course chunks could not be embedded") from error
    finally:
        metrics.record(time.perf_counter() - started)


@app.post("/search")
def search(request: SearchRequest) -> dict:
    started = time.perf_counter()
    try:
        results = collection(request.course_id).query(query_texts=[request.query], n_results=request.limit, include=["documents", "metadatas", "distances"])
        items = []
        for text, metadata, distance in zip(results["documents"][0], results["metadatas"][0], results["distances"][0]):
            items.append({**metadata, "text": text, "relevance": round(max(0.0, min(1.0, 1.0 - float(distance))), 4)})
        return {"items": items, "model_version": "minilm-chroma-1.0.0"}
    except (ValueError, RuntimeError) as error:
        raise HTTPException(status_code=422, detail="Course retrieval failed") from error
    finally:
        metrics.record(time.perf_counter() - started)


@app.delete("/courses/{course_id}/documents/{document_id}")
def delete_document(course_id: int, document_id: int) -> dict:
    target = collection(course_id)
    target.delete(where={"document_id": document_id})
    return {"deleted": True}


@app.get("/metrics", response_class=PlainTextResponse)
def service_metrics() -> str:
    return metrics.render()
