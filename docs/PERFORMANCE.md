# Performance and refactoring notes

The application remains a modular FastAPI desktop portal with independent model sidecars. The refactor preserves API contracts and role behavior while reducing query growth, request blocking, repeated model work, and duplicated lifecycle code.

## Measured API improvement

Run `python scripts/benchmark_hot_paths.py` to reproduce the comparison against a temporary SQLite database with 50 additional courses and students.

| Hot path | Before queries | After queries | Before median | After median |
|---|---:|---:|---:|---:|
| Teacher course list | 55 | 3 | 18.17 ms | 5.10 ms |
| Advisor student analytics | 53 | 2 | 22.49 ms | 5.45 ms |

These are local TestClient measurements, not production capacity claims. Query-count regression assertions protect both routes in the automated suite.

`scripts/load_baseline.py` defaults to 1,000 dashboard requests at 200 concurrent clients and fails if any request fails or p95 exceeds two seconds. Run it against the actual target environment; a local pass is a preflight measurement, not an institutional capacity guarantee.

Release-candidate local preflight on 20 August 2026: 1,000 requests, concurrency 200, zero failures, 242.3 requests/second, 742.8 ms median, and 1,107.0 ms p95. This satisfies the proposal's local concurrency/latency gate but must be repeated on the deployment infrastructure.

With the semantic model already loaded, repeating the same three-segment originality comparison took 55.98 ms cold and 1.74 ms with cached reference embeddings. Model startup time is intentionally excluded from both values.

## Applied optimizations

- Course enrollment counts and latest advisor risk assessments use aggregate/join queries rather than per-record queries.
- Authentication eager-loads the session user in one query, and dashboard counts use consolidated aggregate statements.
- Composite indexes support recent AI jobs, course-document filtering, and audit-log ordering; the additive migration installs them for existing desktop databases.
- Uploaded files share one streaming, validation, hashing, and cleanup path. CPU-heavy document extraction runs in a worker thread instead of blocking the async server loop.
- Originality course references are bounded before chunk retrieval, and each document has a strict character budget.
- The model gateway reuses a bounded HTTP connection pool and closes it during application shutdown.
- The originality service caches normalized semantic embeddings for repeated course-reference segments and avoids repeated argmax and shingle calculations within a check.
- All lightweight desktop model services use one parameterized sidecar lifecycle implementation.
- Course retrieval uses MiniLM/Chroma with a Redis result cache and a bounded lexical fallback.
- Login limiter keys and unknown-route metric labels are bounded to prevent long-running memory growth.
- The browser loads people, materials, and privacy data only when their pages are opened.

## Performance boundaries

- AI inference latency still depends on model size, input length, device selection, and available memory.
- SQLite is suitable for the packaged single-machine graduation demo. A multi-user institutional deployment should use PostgreSQL and production load testing.
- Course knowledge search uses embedded Chroma when available and a bounded lexical scan during degradation.
