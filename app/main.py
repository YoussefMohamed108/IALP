from __future__ import annotations

from contextlib import asynccontextmanager
import json
import logging
import sys
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .config import BASE_DIR, settings
from .database import engine
from .model_gateway import service_health
from .routers import activities, advisors, analytics, audit, auth, courses, dashboard, knowledge, materials, tools, users
from .seed import initialize_database
from .telemetry import http_metrics


STATIC_DIR = BASE_DIR / "app" / "static"
logger = logging.getLogger("ialp.http")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stderr) if sys.stderr is not None else logging.NullHandler()
    if isinstance(handler, logging.StreamHandler):
        handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="IALP API", version="0.1.0", docs_url="/api/docs", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(courses.router)
    app.include_router(activities.router)
    app.include_router(tools.router)
    app.include_router(dashboard.router)
    app.include_router(materials.router)
    app.include_router(analytics.router)
    app.include_router(audit.router)
    app.include_router(advisors.router)
    app.include_router(knowledge.router)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", "")[:64] or uuid.uuid4().hex
        started = time.perf_counter()
        response = await call_next(request)
        duration = time.perf_counter() - started
        http_metrics.observe(request.method, request.url.path, response.status_code, duration)
        logger.info(json.dumps({"event": "http.request", "request_id": request_id, "method": request.method, "path": request.url.path, "status": response.status_code, "duration_ms": round(duration * 1000, 2)}, separators=(",", ":")))
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/health")
    def health():
        database = "healthy"
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception:
            database = "unhealthy"
        return {"status": "healthy" if database == "healthy" else "degraded", "app": settings.app_name, "model_mode": settings.model_mode, "database": database, "services": service_health()}

    @app.get("/metrics", response_class=PlainTextResponse, include_in_schema=False)
    def metrics():
        return http_metrics.render()

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        if path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
