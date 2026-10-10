"""Export a fresh-project PostgreSQL bootstrap from the actual ORM metadata.

This is a bootstrap snapshot, not a timestamped Supabase migration. Existing
projects must use reviewed incremental migrations instead of replaying it.
"""
from sqlalchemy import create_mock_engine
from app.models import Base


def cloud_schema_sql():
    statements = []
    engine = create_mock_engine("postgresql+psycopg://", lambda sql, *args, **kwargs:
                               statements.append("\n".join(line.rstrip() for line in
                                   str(sql.compile(dialect=engine.dialect)).strip().splitlines())))
    Base.metadata.create_all(engine)
    prefix = """-- Fresh IALP project only. No account data or credentials in this snapshot.
CREATE SCHEMA ialp;
REVOKE ALL ON SCHEMA ialp FROM PUBLIC, anon, authenticated;
SET search_path TO ialp, public;
"""
    suffix = "\n".join(f"ALTER TABLE ialp.{table.name} ENABLE ROW LEVEL SECURITY;" for table in Base.metadata.sorted_tables)
    # Python auth and course authorization remain the access boundary. No Data
    # API grants or browser RLS policies: these tables are deliberately private.
    return prefix + ";\n\n".join(statements) + ";\n\n" + suffix + """
REVOKE ALL ON ALL TABLES IN SCHEMA ialp FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA ialp FROM PUBLIC, anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA ialp REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;
INSERT INTO storage.buckets (id, name, public, file_size_limit)
VALUES ('ialp-files', 'ialp-files', false, 26214400)
ON CONFLICT (id) DO NOTHING;
"""


if __name__ == "__main__":
    print(cloud_schema_sql())
