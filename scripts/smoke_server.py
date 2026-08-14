from __future__ import annotations

import os
from pathlib import Path
import sys


root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
build = root / "build"
build.mkdir(exist_ok=True)
os.environ.setdefault("IALP_DATABASE_URL", f"sqlite:///{(build / 'visual-smoke.db').as_posix()}")
os.environ.setdefault("IALP_STORAGE_DIR", str(build / "visual-smoke-uploads"))

import uvicorn

from app.main import app


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8877, log_level="warning")
