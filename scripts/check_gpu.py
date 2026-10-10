"""Verify that the IALP Python environment can execute CUDA workloads."""

from __future__ import annotations

import json
import time

import torch


def main() -> None:
    if not torch.cuda.is_available():
        raise SystemExit("CUDA is unavailable in this Python environment")
    device = torch.device("cuda:0")
    left = torch.randn((4096, 4096), device=device, dtype=torch.bfloat16)
    torch.cuda.synchronize()
    started = time.perf_counter()
    result = left @ left
    torch.cuda.synchronize()
    print(
        json.dumps(
            {
                "status": "ok",
                "torch": torch.__version__,
                "cuda_runtime": torch.version.cuda,
                "device": torch.cuda.get_device_name(0),
                "compute_capability": list(torch.cuda.get_device_capability(0)),
                "bfloat16": torch.cuda.is_bf16_supported(),
                "matmul_seconds": round(time.perf_counter() - started, 4),
                "checksum": round(float(result[0, 0]), 3),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
