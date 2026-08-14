# IALP desktop and web application

This repository implements the application foundation described in the graduation proposal: a FastAPI backend, responsive HTML/CSS/JavaScript dashboard, role-based permissions, relational database, desktop shell, and integration points for nine independent AI services.

## Completed platform scope

Everything outside the nine AI implementations is wired and usable:

- Admin, teacher, student, and academic-advisor authentication with server-enforced role permissions.
- Account creation/deactivation, course lifecycle, enrollment, and teacher ownership rules.
- Course-material upload, listing, authenticated download, and archival.
- University-style coursework calendar: teachers schedule assignments, quizzes, and projects; enrolled students see published deadlines.
- PDF, PPTX, and DOCX attachments inside every permitted AI tool, with local text extraction and model-context delivery.
- Collision-safe UUID storage, SHA-256 checksums, file-size/type validation, and additive desktop database migration.
- Student-model persistence, engagement consent, privacy-scoped advisor risk analytics, teacher academic analytics, and admin audit logs.
- Role-correct dashboards: students never receive upload, enrollment, analytics, or audit controls.
- Student lecture library with authenticated downloads for enrolled courses.
- Searchable course-content chunks, safe service fallback, login/AI rate limits, request IDs, metrics, structured logs, Docker/PostgreSQL support, API docs, CI, tests, and Windows packaging.

The AI workspace is explicitly an integration stub. It demonstrates each service contract in mock mode; it does not claim that any of the nine models is trained or production-ready.


## Run locally

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-build.txt
.\.venv\Scripts\python.exe desktop.py
```

The API documentation is available at `http://127.0.0.1:8765/api/docs` while the app is running.

## Demo accounts

| Role | Email | Password |
|---|---|---|
| Admin | `admin@ialp.local` | `Admin123!` |
| Teacher | `teacher@ialp.local` | `Teacher123!` |
| Student | `student@ialp.local` | `Student123!` |

Change these credentials before any real pilot. They are seeded only when the database is empty.

## Build the Windows executable

Run `./build.ps1`. It creates `dist/IALP.exe` after installing dependencies and passing tests. The executable bundles the local API and frontend. The packaged desktop database is stored persistently in `%LOCALAPPDATA%\IALP\ialp.db`; use PostgreSQL through `IALP_DATABASE_URL` for shared or production deployments.

## Model integration

The app works in deterministic mock mode today so the complete interface and permissions can be tested before models are ready. See `ARCHITECTURE.md` and `.env.example` to connect each real service. Keep models independently deployable, health-checked, and observable as required by the proposal.

AI-tool attachments are parsed immediately with PyMuPDF, python-pptx, or python-docx and passed to the selected model service as `documents` in the prediction payload. Each file is persisted with a UUID key, checksum, extraction counts, and job ownership in `ai_job_attachments`. Course materials are also extracted into bounded searchable chunks. Text-based documents work now; scanned PDF pages use Tesseract OCR when it is installed and discoverable. Embeddings remain the future RAG model/index responsibility.

## Production checklist

- Replace demo credentials and use institution SSO or a hardened identity provider.
- Run PostgreSQL with backups and row-level security; use Redis for cache, rate limits, and queues.
- Store uploaded files in object storage and scan them before ingestion.
- Add Alembic migrations before evolving the schema.
- Put the API behind TLS, restrict CORS, and manage secrets outside source control.
- Connect `/metrics` and JSON logs to the institution's Prometheus/Grafana and log stack; run the included load baseline in the target environment.

See `PROPOSAL_COMPLIANCE.md` for the proposal-by-proposal status and `OPERATIONS.md` for deployment, backup, monitoring, and rollback guidance.
