from __future__ import annotations

from sqlalchemy import inspect, text

from .database import engine


CONTENT_COLUMNS = {
    "storage_key": "VARCHAR(255)",
    "mime_type": "VARCHAR(120)",
    "size_bytes": "INTEGER DEFAULT 0 NOT NULL",
    "checksum_sha256": "VARCHAR(64)",
    "is_visible": "BOOLEAN DEFAULT TRUE NOT NULL",
    "status": "VARCHAR(32) DEFAULT 'queued' NOT NULL",
    "chunk_count": "INTEGER DEFAULT 0 NOT NULL",
}


def upgrade_schema() -> None:
    """Apply small additive migrations for existing desktop databases."""
    inspector = inspect(engine)
    if "content_documents" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("content_documents")}
    missing = [(name, ddl) for name, ddl in CONTENT_COLUMNS.items() if name not in existing]
    if not missing:
        return
    with engine.begin() as connection:
        for name, ddl in missing:
            connection.execute(text(f"ALTER TABLE content_documents ADD COLUMN {name} {ddl}"))
