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
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .config import BASE_DIR, settings
from .database import engine
from .model_gateway import close_service_client, service_health
from .cache import close_cache
from .routers import activities, advisors, analytics, assistant, audit, auth, courses, dashboard, knowledge, llm_settings, materials, tools, users
from .seed import initialize_database
from .telemetry import http_metrics
from .startup import startup_status
from .routers import web_tasks, campus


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
    web_tasks.recover_interrupted_tasks()
    try:
        yield
    finally:
        await web_tasks.close_tasks()
        await close_service_client()
        await close_cache()
        from .shared_campus import connections
        for client in list(connections.values()):
            client.close()
        connections.clear()


def create_app() -> FastAPI:
    app = FastAPI(title="IALP API", version="1.0.0-rc1", docs_url=None if settings.public_mode else "/api/docs",
                  openapi_url=None if settings.public_mode else "/openapi.json", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(courses.router)
    app.include_router(activities.router)
    app.include_router(tools.router)
    app.include_router(assistant.router)
    app.include_router(dashboard.router)
    app.include_router(materials.router)
    app.include_router(analytics.router)
    app.include_router(audit.router)
    app.include_router(advisors.router)
    app.include_router(knowledge.router)
    app.include_router(llm_settings.router)
    app.include_router(web_tasks.router)
    app.include_router(campus.router)

    @app.get("/project", include_in_schema=False)
    def project_guide():
        return FileResponse(STATIC_DIR / "project-guide.html")

    @app.exception_handler(RequestValidationError)
    async def safe_validation_error(request: Request, exc: RequestValidationError):
        # Never echo a settings request body or raw submitted credential.
        if request.url.path.startswith(("/api/llm/cloud-settings", "/api/campus")):
            detail = "Invalid campus details. Check the email, password length and record fields." if request.url.path.startswith("/api/campus") else "Invalid AI settings. Check the model IDs and use a text API key."
            return JSONResponse(status_code=422, content={"detail": detail})
        from fastapi.exception_handlers import request_validation_exception_handler
        return await request_validation_exception_handler(request, exc)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", "")[:64] or uuid.uuid4().hex
        started = time.perf_counter()
        if settings.public_mode and request.url.path == "/metrics":
            from fastapi.responses import JSONResponse
            return JSONResponse({"detail": "Not available on the public backend"}, status_code=404)
        if settings.public_mode and request.url.path == "/api/auth/login" and request.method == "POST":
            from .rate_limit import limiter
            from fastapi.responses import JSONResponse
            address = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")
            if retry := limiter.record(f"public-login:{address}", 20, 60):
                return JSONResponse({"detail": "Too many login attempts"}, status_code=429, headers={"Retry-After": str(retry)})
        response = await call_next(request)
        duration = time.perf_counter() - started
        http_metrics.observe(request.method, request.url.path, response.status_code, duration)
        logger.info(json.dumps({"event": "http.request", "request_id": request_id, "method": request.method, "path": request.url.path, "status": response.status_code, "duration_ms": round(duration * 1000, 2)}, separators=(",", ":")))
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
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

    @app.get("/api/startup")
    def startup():
        return startup_status()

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
