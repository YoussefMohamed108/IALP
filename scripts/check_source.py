"""One local/CI entry point for syntax, unused imports and frontend unit tests.

No models are loaded and no provider requests or deployments are performed.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOTS = ("app", "ai_services", "scripts", "tests", "deployment")
EXCLUDED_PARTS = {"__pycache__", "private", "web-site", "project-guide", "test_uploads"}


def python_sources():
    for directory in SOURCE_ROOTS:
        for path in sorted((ROOT / directory).rglob("*.py")):
            if not EXCLUDED_PARTS.intersection(path.relative_to(ROOT).parts):
                yield path
    yield ROOT / "desktop.py"


def run(command):
    subprocess.run(command, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node", help="Optional path to the Node.js executable")
    parser.add_argument("--skip-ui", action="store_true", help="Python-only check")
    args = parser.parse_args()
    sources = list(python_sources())
    for source in sources:
        compile(source.read_bytes(), str(source), "exec")
    print(f"Python syntax: {len(sources)} files", flush=True)
    run([sys.executable, "-m", "ruff", "check", *SOURCE_ROOTS, "desktop.py"])
    if not args.skip_ui:
        node = args.node or shutil.which("node")
        if not node:
            raise SystemExit("Install Node.js or pass --node PATH to run the UI checks.")
        javascript = sorted((ROOT / "app/static").glob("*.js"))
        for script in javascript:
            run([node, "--check", str(script)])
        tests = sorted((ROOT / "tests").glob("*.test.cjs"))
        run([node, "--test", *map(str, tests)])
        print(f"JavaScript syntax: {len(javascript)} files; UI test files: {len(tests)}", flush=True)


if __name__ == "__main__":
    main()
