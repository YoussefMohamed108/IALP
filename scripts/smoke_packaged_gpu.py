"""Exercise the same automatic GPU lifecycle used by the packaged desktop app."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys


root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
os.environ["IALP_AUTO_GPU"] = "1"
os.environ["IALP_PROJECT_ROOT"] = str(root)
os.environ.pop("IALP_MODEL_MODE", None)

from desktop import _service_json, start_packaged_gpu_sidecar, stop_gpu_sidecar


def main() -> None:
    process = start_packaged_gpu_sidecar()
    try:
        runtime = _service_json("http://127.0.0.1:8010/health", timeout=5)
        if not runtime.get("loaded") or runtime.get("device") == "CPU":
            raise RuntimeError(f"Automatic packaged GPU startup failed: {runtime}")
        print(json.dumps(runtime, indent=2))
    finally:
        stop_gpu_sidecar(process)


if __name__ == "__main__":
    main()
