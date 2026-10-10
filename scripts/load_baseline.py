from __future__ import annotations

import asyncio
import os
import statistics
import time

import httpx


BASE_URL = os.getenv("IALP_LOAD_URL", "http://127.0.0.1:8765")
REQUESTS = int(os.getenv("IALP_LOAD_REQUESTS", "1000"))
CONCURRENCY = int(os.getenv("IALP_LOAD_CONCURRENCY", "200"))


async def main() -> None:
    timeout = httpx.Timeout(15)
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=timeout) as client:
        login = await client.post("/api/auth/login", json={"email": "student@ialp.local", "password": "Student123!"})
        login.raise_for_status()
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        semaphore = asyncio.Semaphore(CONCURRENCY)

        async def request_dashboard() -> tuple[int, float]:
            async with semaphore:
                started = time.perf_counter()
                response = await client.get("/api/dashboard", headers=headers)
                return response.status_code, time.perf_counter() - started

        started = time.perf_counter()
        results = await asyncio.gather(*(request_dashboard() for _ in range(REQUESTS)))
        elapsed = time.perf_counter() - started

    statuses = [status for status, _ in results]
    latencies = sorted(duration * 1000 for _, duration in results)
    p95 = latencies[max(0, int(len(latencies) * 0.95) - 1)]
    failures = sum(status != 200 for status in statuses)
    print(f"requests={REQUESTS} concurrency={CONCURRENCY} failures={failures} throughput_rps={REQUESTS / elapsed:.1f} p50_ms={statistics.median(latencies):.1f} p95_ms={p95:.1f}")
    if failures or p95 > 2000:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
