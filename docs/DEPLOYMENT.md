# Deployment runbook

IALP is deployment-ready but has not been deployed to an institution. Use versioned container images and managed PostgreSQL in production; never commit database credentials or student data.

## Preflight

1. Run `python -m pytest -q`, `python -m compileall -q app ai_services desktop.py`, and `node --check app/static/app.js`.
2. Run `docker compose config` and build the ten AI/knowledge services plus the API.
3. Set a strong `IALP_DATABASE_URL`, enable TLS at the ingress, and store secrets in the platform secret manager.
4. Back up PostgreSQL and the Chroma volume, and confirm restore before onboarding students.
5. Complete institutional ethics/privacy review and define retention periods before enabling camera consent.

## Docker Compose staging

`docker compose up --build` starts PostgreSQL, Redis, the application, nine independently health-checked AI modules, and embedded Chroma retrieval. The generative services default to safe baselines in containers; mount the approved Qwen artifact and set the GPU environment for CUDA inference.

## Kubernetes production handoff

Create the namespace and database secret, render the checked generator, and apply it:

```powershell
kubectl create namespace ialp
kubectl -n ialp create secret generic ialp-secrets --from-literal=database-url='<managed-postgresql-url>'
$env:IALP_IMAGE_REGISTRY='ghcr.io/your-org/ialp'
python deployment/k8s/generate.py | kubectl apply -f -
```

The manifest uses two API replicas, rolling updates, health probes, resource limits, Prometheus annotations, and API autoscaling from 2–8 replicas. Add an ingress/certificate resource specific to the institution and enforce network policies before public exposure.

## Operations and rollback

- Scrape `/metrics` and every service `/metrics` with `deployment/prometheus/prometheus.yml`; load `alert_rules.yml`.
- Alert on availability, 5xx rate, model latency, feedback rejection/drift, disk capacity, and PostgreSQL backup failures.
- Roll back by pinning the previous immutable image digest; database migrations in this release are additive.
- AI service failure degrades to grounded/local behavior while course, material, deadline, account, and privacy workflows remain available.
- Run a controlled pilot with at least 30 students for four weeks before claiming the proposal's learning-gain, satisfaction, or observed-uptime targets.
