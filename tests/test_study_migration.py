"""Additive upgrade keeps old lecture/chat data and honestly marks unknown visuals."""
from sqlalchemy import create_engine, inspect, text


def test_study_migration_is_idempotent_and_preserves_legacy_context(monkeypatch):
    from app import migrations
    engine = create_engine('sqlite:///:memory:')
    with engine.begin() as db:
        db.execute(text('CREATE TABLE content_documents (id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL)'))
        db.execute(text('INSERT INTO content_documents VALUES (4, 2)'))
        db.execute(text('CREATE TABLE assistant_preferences (user_id INTEGER PRIMARY KEY, response_style VARCHAR(24))'))
        db.execute(text("INSERT INTO assistant_preferences VALUES (7, 'concise')"))
        db.execute(text('CREATE TABLE assistant_conversations (id VARCHAR(32) PRIMARY KEY, title TEXT, context_job_id INTEGER)'))
        db.execute(text("INSERT INTO assistant_conversations VALUES ('original', 'Existing lecture chat', 44)"))
        db.execute(text('CREATE TABLE ai_job_attachments (id INTEGER PRIMARY KEY, original_name TEXT)'))
        db.execute(text("INSERT INTO ai_job_attachments VALUES (8, 'original.pptx')"))
    monkeypatch.setattr(migrations, 'engine', engine)
    migrations.upgrade_schema(); migrations.upgrade_schema()
    with engine.connect() as db:
        assert db.execute(text('SELECT response_style, language, explanation_level FROM assistant_preferences')).one() == ('concise', 'English', 'intermediate')
        assert db.execute(text('SELECT title, context_job_id, context_document_ids FROM assistant_conversations')).one() == ('Existing lecture chat', 44, None)
        assert db.execute(text('SELECT original_name, visual_status FROM ai_job_attachments')).one() == ('original.pptx', 'unknown')
        assert db.scalar(text('SELECT course_id FROM content_documents')) == 2
    assert 'extracted_characters' in {row['name'] for row in inspect(engine).get_columns('content_documents')}
