from sqlalchemy import create_engine, inspect, text


def test_existing_desktop_database_gains_nullable_unique_username(monkeypatch):
    from app import migrations

    old_engine = create_engine("sqlite:///:memory:")
    with old_engine.begin() as connection:
        connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(255) NOT NULL)"))
        connection.execute(text("INSERT INTO users (id, email) VALUES (1, 'existing@example.com')"))
        connection.execute(text("CREATE TABLE content_documents (id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL)"))
    monkeypatch.setattr(migrations, "engine", old_engine)
    migrations.upgrade_schema()
    migrations.upgrade_schema()
    inspector = inspect(old_engine)
    assert "username" in {column["name"] for column in inspector.get_columns("users")}
    with old_engine.begin() as connection:
        assert connection.scalar(text("SELECT username FROM users WHERE id = 1")) is None
        connection.execute(text("INSERT INTO users (id, email, username) VALUES (2, 'new@example.com', 'student123')"))
