"""Which half of the split website this process serves.

* ``full`` (default): desktop/local app. Every route is served from one origin.
* ``light``: the Vercel Function. Accounts, courses, deadlines, dashboards and
  material downloads only. It never runs models, document ingestion or Ollama.
* ``ai``: the owner's PC behind a tunnel. Serves the AI routes (and, as a
  fallback, everything else) against the same Supabase database and storage.

The browser uses the same path list (``app/static/backend-routing.js``) to send
AI requests to the PC origin and everything else to the website origin.
"""
from __future__ import annotations

import os
import re

ROLES = {"full", "light", "ai"}

# (method or "*", path regex). Keep in sync with app/static/backend-routing.js.
AI_ROUTES = (
    ("*", r"/api/web/tasks(/.*)?"),
    ("POST", r"/api/assistant/messages(-with-attachments)?"),
    ("POST", r"/api/tools/[^/]+/run(-with-attachments)?"),
    ("*", r"/api/llm(/.*)?"),
    ("*", r"/api/knowledge(/.*)?"),
    ("POST", r"/api/courses/\d+/materials"),
    ("POST", r"/api/advisors/students/\d+/risk-assessments"),
    ("GET", r"/api/startup"),
)
_COMPILED = tuple((method, re.compile(pattern)) for method, pattern in AI_ROUTES)


def deployment_role() -> str:
    role = os.getenv("IALP_DEPLOYMENT_ROLE", "full").strip().lower() or "full"
    if role not in ROLES:
        raise RuntimeError("IALP_DEPLOYMENT_ROLE must be full, light or ai")
    return role


def is_light() -> bool:
    return deployment_role() == "light"


def is_ai() -> bool:
    return deployment_role() == "ai"


def is_ai_route(method: str, path: str) -> bool:
    method = method.upper()
    if method == "OPTIONS":
        return False
    return any((wanted == "*" or wanted == method) and pattern.fullmatch(path) for wanted, pattern in _COMPILED)


def allowed_origins() -> list[str]:
    """Website origins allowed to call the PC backend from the browser."""
    values = [value.strip().rstrip("/") for value in os.getenv("IALP_ALLOWED_ORIGINS", "").split(",")]
    return [value for value in values if re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?", value)]
