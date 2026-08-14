# IALP operations runbook

## Supported deployment profiles

- Desktop demonstration: `dist/IALP.exe`, SQLite and uploads under `%LOCALAPPDATA%\IALP`.
- Shared staging/pilot: containerized API, PostgreSQL, external object storage, TLS reverse proxy, and the nine independently deployed model services when ready.

The desktop executable is for demonstrations and a single workstation. It is not a multi-user production server.

## Configuration and secrets

Copy `.env.example` into the deployment secret manager; do not commit a populated `.env`. Change all seeded demo passwords before a pilot. Terminate TLS at the ingress and expose only the API/portal port. Bearer sessions are hashed in the database and expire after `IALP_SESSION_HOURS`.

## Health, metrics, and logs

- Liveness/readiness summary: `GET /api/health` (database plus all nine model-service contracts).
- Prometheus text metrics: `GET /metrics`.
- Application output is one-line JSON with request ID, method, normalized path, response status, and duration; it intentionally excludes tokens, request bodies, and student data.
- Every response includes `X-Request-ID` for correlation.

Alert on database `unhealthy`, sustained HTTP 5xx responses, p95 latency above 2 seconds, or repeated degraded model results. Model-service outages return an explicitly marked local placeholder rather than breaking the academic portal.

## Backup and restore

For PostgreSQL, take encrypted daily logical backups and provider snapshots; retain them according to the institution's academic-record policy. Test restoration to an isolated staging database at least monthly. Back up object storage separately and preserve document checksums. For desktop demonstrations, close IALP and copy `%LOCALAPPDATA%\IALP` to encrypted storage.

## Release and rollback

1. Run the CI quality gate and the live load baseline: `python scripts/load_baseline.py`.
2. Back up the database and uploaded objects.
3. Deploy to staging, run role/access smoke tests, then promote the immutable image.
4. If health or error-rate gates fail, restore the previous image. Schema changes must remain backward compatible until the prior release is retired.

The included startup migration is additive for the desktop build. Before a shared pilot, convert schema changes into reviewed Alembic revisions and test forward/backward compatibility on a copy of production data.

## Incident priorities

Revoke sessions and isolate the service for suspected credential or student-data exposure. Preserve audit logs, request IDs, deployment version, and database snapshots. Notify the institution's data owner and follow its breach/retention policy. Never place raw student work or authentication tokens in tickets or chat.
