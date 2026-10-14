"""Pin the entire test process to disposable data before test collection imports."""
import os
from pathlib import Path
import shutil
import tempfile

_project = Path(__file__).resolve().parents[1]
(_project / "tmp").mkdir(exist_ok=True)
_test_root = Path(tempfile.mkdtemp(prefix="regression-tests-", dir=_project / "tmp"))
os.environ["IALP_DATABASE_URL"] = f"sqlite:///{(_test_root / 'test.db').as_posix()}"
os.environ["IALP_STORAGE_DIR"] = str(_test_root / "uploads")
os.environ["IALP_PUBLIC_MODE"] = "0"
# Provider tests must never use ambient credentials or make paid API calls.
for _name in ("GEMINI_API_KEY", "IALP_LLM_PROVIDER", "IALP_SETTINGS_ENCRYPTION_KEY",
              "IALP_CLOUD_MODE", "IALP_STORAGE_PROVIDER", "SUPABASE_SECRET_KEY"):
    os.environ.pop(_name, None)

# Initialize the test database binding now, before legacy test modules set env
# variables or import application code. The live databases are never opened.
from app.database import engine

assert Path(engine.url.database).resolve() == (_test_root / "test.db").resolve()


def pytest_sessionfinish(session, exitstatus):
    """Keep failed-run evidence; remove successful disposable databases/uploads."""
    engine.dispose()
    if exitstatus == 0:
        target = _test_root.resolve()
        assert target.parent == (_project / "tmp").resolve()
        assert target.name.startswith("regression-tests-")
        shutil.rmtree(target)
