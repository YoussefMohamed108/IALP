"""Vercel Function entrypoint: the IALP "light" API (no AI, no model runtimes).

Accounts, courses, deadlines, dashboards and material downloads run here
against Supabase Postgres + Storage. AI routes answer 503 here; the browser
sends them to the owner's PC instead (see app/deployment_role.py).
"""
import os
from pathlib import Path
import sys

os.environ["IALP_DEPLOYMENT_ROLE"] = "light"
os.environ.setdefault("IALP_PUBLIC_MODE", "1")
os.environ.setdefault("IALP_STORAGE_PROVIDER", "supabase")
os.environ.setdefault("IALP_DATABASE_SCHEMA", "ialp")
os.environ.setdefault("IALP_MODEL_MODE", "service")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if not os.getenv("IALP_DATABASE_URL", "").startswith("postgresql+psycopg://"):
    raise RuntimeError("Set IALP_DATABASE_URL (Supabase pooler, postgresql+psycopg://...sslmode=require) in the Vercel project settings.")

from app.main import app as _ialp_app  # noqa: E402

app = _ialp_app
