from __future__ import annotations

import os
import re
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


def connection_options(url):
    if url.startswith("sqlite"):
        return {"check_same_thread": False}
    # Supabase transaction poolers cannot use psycopg's automatic prepared statements.
    if url.startswith("postgresql+psycopg:"):
        schema = os.getenv("IALP_DATABASE_SCHEMA", "public")
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema):
            raise ValueError("IALP_DATABASE_SCHEMA must be a simple PostgreSQL schema name")
        return {"prepare_threshold": None, "options": f"-csearch_path={schema},public"}
    if os.getenv("IALP_DATABASE_SCHEMA"):
        raise ValueError("Private cloud schemas require a postgresql+psycopg database URL")
    return {}


connect_args = connection_options(settings.database_url)
engine = create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
