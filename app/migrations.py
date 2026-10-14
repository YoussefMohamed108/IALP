from __future__ import annotations

from sqlalchemy import inspect, text
import uuid

from .database import engine


CONTENT_COLUMNS = {
    "storage_key": "VARCHAR(255)",
    "mime_type": "VARCHAR(120)",
    "size_bytes": "INTEGER DEFAULT 0 NOT NULL",
    "checksum_sha256": "VARCHAR(64)",
    "is_visible": "BOOLEAN DEFAULT TRUE NOT NULL",
    "status": "VARCHAR(32) DEFAULT 'queued' NOT NULL",
    "chunk_count": "INTEGER DEFAULT 0 NOT NULL",
    "embedding_status": "VARCHAR(32) DEFAULT 'pending' NOT NULL",
    "extracted_characters": "INTEGER DEFAULT 0 NOT NULL",
    "image_count": "INTEGER DEFAULT 0 NOT NULL",
    "visual_status": "VARCHAR(32) DEFAULT 'unknown' NOT NULL",
    "visual_detail": "TEXT DEFAULT '' NOT NULL",
}

CONTENT_CHUNK_COLUMNS = {
    "topic_label": "VARCHAR(160)",
    "bloom_level": "VARCHAR(32)",
}

INDEXES = {
    "ix_content_documents_course_visibility_status": "CREATE INDEX ix_content_documents_course_visibility_status ON content_documents (course_id, is_visible, status)",
    "ix_ai_jobs_requester_created": "CREATE INDEX ix_ai_jobs_requester_created ON ai_jobs (requested_by_id, created_at)",
    "ix_audit_logs_created": "CREATE INDEX ix_audit_logs_created ON audit_logs (created_at)",
}
INDEX_TABLES = {
    "ix_content_documents_course_visibility_status": "content_documents",
    "ix_ai_jobs_requester_created": "ai_jobs",
    "ix_audit_logs_created": "audit_logs",
}


def upgrade_schema() -> None:
    """Apply small additive migrations for existing desktop databases."""
    inspector = inspect(engine)
    if "content_documents" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("content_documents")}
    missing = [(name, ddl) for name, ddl in CONTENT_COLUMNS.items() if name not in existing]
    has_chunks = "content_chunks" in inspector.get_table_names()
    chunk_existing = {column["name"] for column in inspector.get_columns("content_chunks")} if has_chunks else set()
    chunk_missing = [(name, ddl) for name, ddl in CONTENT_CHUNK_COLUMNS.items() if name not in chunk_existing] if has_chunks else []
    assistant_columns = {column["name"] for column in inspector.get_columns("assistant_preferences")} if "assistant_preferences" in inspector.get_table_names() else set()
    user_columns = {column["name"] for column in inspector.get_columns("users")} if "users" in inspector.get_table_names() else set()
    tables = set(inspector.get_table_names())
    message_columns = {column["name"] for column in inspector.get_columns("assistant_messages")} if "assistant_messages" in tables else set()
    user_indexes = {index["name"] for index in inspector.get_indexes("users")} if user_columns else set()
    existing_indexes = {index["name"] for table in ("content_documents", "ai_jobs", "audit_logs")
                        if table in tables for index in inspector.get_indexes(table)}
    with engine.begin() as connection:
        if user_columns and "is_advisor" not in user_columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN is_advisor BOOLEAN DEFAULT FALSE NOT NULL"))
        for name, ddl in missing:
            connection.execute(text(f"ALTER TABLE content_documents ADD COLUMN {name} {ddl}"))
        for name, ddl in chunk_missing:
            connection.execute(text(f"ALTER TABLE content_chunks ADD COLUMN {name} {ddl}"))
        if assistant_columns and "learning_preference" not in assistant_columns:
            connection.execute(text("ALTER TABLE assistant_preferences ADD COLUMN learning_preference VARCHAR(300) DEFAULT '' NOT NULL"))
        for name, ddl in {"memory_enabled": "BOOLEAN DEFAULT TRUE NOT NULL", "memory_notes": "VARCHAR(300) DEFAULT '' NOT NULL",
                          "language": "VARCHAR(24) DEFAULT 'English' NOT NULL", "explanation_level": "VARCHAR(24) DEFAULT 'intermediate' NOT NULL"}.items():
            if assistant_columns and name not in assistant_columns:
                connection.execute(text(f"ALTER TABLE assistant_preferences ADD COLUMN {name} {ddl}"))
        for table, additions in {
            "cloud_ai_settings": {"vision_provider": "VARCHAR(20) DEFAULT 'auto' NOT NULL",
                                  "local_vision_model": "VARCHAR(200) DEFAULT '' NOT NULL"},
            "assistant_conversations": {"context_document_ids": "JSON", "context_attachment_ids": "JSON"},
            "ai_job_attachments": {"visual_status": "VARCHAR(32) DEFAULT 'unknown' NOT NULL", "visual_detail": "TEXT DEFAULT '' NOT NULL",
                                   "is_retained": "BOOLEAN DEFAULT TRUE NOT NULL"},
        }.items():
            columns = {column["name"] for column in inspector.get_columns(table)} if table in tables else set()
            for name, ddl in additions.items():
                if columns and name not in columns:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
        if message_columns:
            if "conversation_id" not in message_columns:
                connection.execute(text("ALTER TABLE assistant_messages ADD COLUMN conversation_id VARCHAR(32) REFERENCES assistant_conversations(id) ON DELETE CASCADE"))
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_assistant_messages_conversation_id ON assistant_messages (conversation_id)"))
            # Preserve every legacy message; only group unassigned rows. Re-running is safe.
            legacy = connection.execute(text("SELECT user_id, course_id, MIN(created_at) AS started, MAX(created_at) AS latest FROM assistant_messages WHERE conversation_id IS NULL GROUP BY user_id, course_id")).mappings().all()
            for group in legacy:
                ident = uuid.uuid4().hex
                connection.execute(text("INSERT INTO assistant_conversations (id, user_id, course_id, title, created_at, updated_at) VALUES (:id, :user_id, :course_id, 'Previous course conversation', :started, :latest)"), {**group, "id": ident})
                connection.execute(text("UPDATE assistant_messages SET conversation_id=:id WHERE user_id=:user_id AND course_id=:course_id AND conversation_id IS NULL"), {"id": ident, "user_id": group["user_id"], "course_id": group["course_id"]})
        if user_columns and "username" not in user_columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN username VARCHAR(80)"))
        if user_columns:
            if "ix_users_username" not in user_indexes:
                connection.execute(text("CREATE UNIQUE INDEX ix_users_username ON users (username)"))
        for name, ddl in INDEXES.items():
            if INDEX_TABLES[name] in tables and name not in existing_indexes:
                connection.execute(text(ddl))
