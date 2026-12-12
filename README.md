# IALP desktop and web application

## Current deployment direction — 12 December 2026

The project is a hosted website again: the UI and a light Python API run on Vercel, all data (accounts, courses, chats, lecture files) lives in Supabase, and the AI backend runs on the owner's PC behind a Cloudflare tunnel. The site stays usable for courses, deadlines and files when the PC is off. Setup and daily use: [deployment/WEBSITE.md](deployment/WEBSITE.md). The desktop app below still works unchanged.

## Previous deployment direction — 13 October 2026

The public website is moving to a static project/download/hardware guide. The Windows app runs Ollama locally, optionally uses per-account Gemini keys with discovered model dropdowns, and provides a compact Supabase shared-campus workspace. Administrator, Lecturer and Student are the three roles; advising is an assigned lecturer permission. New AI-chat files are temporary.

Source maintenance and the 14 October refactor are documented in [the refactoring report](docs/CODE_REFACTORING_2026-10-14.md). Install `requirements-test.txt`, then run `python scripts/check_source.py` and `python -m pytest tests -q` before packaging. Tests needing the optional engagement training runtime explicitly skip when it is absent; install `requirements-engagement.txt` to run those too (the CUDA-only smoke additionally needs a supported GPU). `scripts/cleanup_generated.ps1` previews safe generated-file cleanup; `-Apply` archives the verified targets outside the repository for recovery. It never cleans model data or private deployment settings.

Start with [desktop/shared-campus release notes](docs/DESKTOP_SUPABASE_RELEASE.md). This is a testing release: local academic records are not yet fully migrated into the shared campus, and specialist ML runtimes/weights are separate from the EXE. The older deployment notes below are retained as historical alternatives, not the current release topology.

The PC-backed website deployment is documented in [deployment/WEBSITE.md](deployment/WEBSITE.md).

For the current implementation, provider switching, fresh-clone setup, private artifact transfer, validation results, and remaining work, start with [HANDOVER.md](HANDOVER.md). Earlier model/deployment records describe their dated validation stages, not a production-readiness guarantee.

This repository implements the release-candidate described in the graduation proposal: a FastAPI backend, responsive HTML/CSS/JavaScript dashboard, role-based permissions, relational database, desktop shell, embedded course retrieval, and nine independent AI services.

## Completed platform scope

The application and all nine module workflows are wired and usable:

- Admin, lecturer, student, and academic-advisor authentication with server-enforced role permissions. Local accounts may sign in by email or an optional university-style username; this is not MSA SSO.
- Site admins provision accounts and assign lecturers to units. Lecturers manage only their assigned units, activities, materials, and enrolments of existing student accounts; students see only enrolled units. Advisors remain a project-specific support role.
- A Moodle-inspired Dashboard → My courses → Unit page presents learning materials, assignments, and deadlines together. This follows MSA's published student/instructor guides; exact private-theme parity requires authenticated reference screenshots.
- Course-material upload, listing, authenticated download, and archival.
- University-style coursework calendar: teachers schedule assignments, quizzes, and projects; enrolled students see published deadlines.
- PDF, PPTX, and DOCX attachments inside every permitted AI tool, with local text extraction and model-context delivery.
- Collision-safe UUID storage, SHA-256 checksums, file-size/type validation, and additive desktop database migration.
- Student-model persistence, engagement consent, privacy-scoped advisor risk analytics, teacher academic analytics, and admin audit logs.
- Role-correct dashboards: students never receive upload, enrollment, analytics, or audit controls.
- Student lecture library with authenticated downloads for enrolled courses.
- Searchable course-content chunks, safe service fallback, login/AI rate limits, request IDs, metrics, structured logs, Docker/PostgreSQL support, API docs, CI, tests, and Windows packaging.

The generative modules support local Ollama, the legacy Qwen3-4B CUDA service, and owner-configured Gemini text/vision. Dropout early warning uses XGBoost/TreeSHAP; originality combines PAN-evaluated lexical/semantic matching with a conservative HC3/M4 classifier; learning paths use course-scoped collaborative filtering; the tutor uses Chroma/MiniLM RAG; difficulty uses MAP Rasch estimation; and engagement fuses behavioral signals with an experimental opt-in DAiSEE face-aligned R3D-18 model. Generated grades, warnings, integrity evidence, and engagement signals remain advisory and human-reviewed.

Model artifacts, release gates, checksums, and exact trained-versus-pretrained provenance are documented in `docs/MODEL_RELEASE.md`. Regenerate the local machine-readable registry with `python scripts/finalize_models.py`.


## Run locally

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-build.txt
.\.venv\Scripts\python.exe desktop.py
```

The API documentation is available at `http://127.0.0.1:8765/api/docs` while the app is running.

### Run with the Phase 1 GPU models

After the one-time GPU dependency and model download described in `docs/PHASE1_AI_MODULES.md`, run:

```powershell
.\run-gpu.ps1
```

The portal opens first while the shared Qwen server on port 8010 and the other AI sidecars prepare in the background. A status banner reports preparation; courses, materials, and account tools are usable immediately. AI requests return a clear retry message until preparation finishes. Closing the app stops locally created sidecars, including during model warm-up. Qwen and engagement inference use CUDA; tabular, originality, and retrieval workloads preserve VRAM on CPU.

The current desktop build uses Ollama for its text and vision tasks; it does not start the built-in Qwen sidecar. The older GPU service can still be run separately with the launcher when developing that backend:

```powershell
.\run-gpu.ps1 -UseExecutable
```

Model weights stay outside the executable. The current build requires the Ollama models described below; `IALP_AUTO_GPU=0` affects only the legacy built-in sidecar.

## Choose your own language model

The **AI learning tools** page is now a course-scoped conversation. Ask a course question, request a summary, or ask for practice questions/MCQs; IALP routes the message to tutoring, slide summarization, or quiz generation and labels the tool used. A combined request such as “Summarize this lecture and make 5 MCQs” runs both tools in one turn against the same attached document and displays the summary first. Attach PDF, PPTX, or DOCX files in the chat. Conversations, response style, and the optional “How I like to learn” note are stored per account, not shared with other users. Course permissions still apply. Grading, originality, learning paths, adaptive difficulty, engagement, and advisor risk stay in dedicated controls because they require structured evidence, consent, or staff review.

Type `/` at the start of a chat message to choose a tool from the suggestion menu. `/quiz` (or `/quiz-generator`), `/summary` (or `/slide-summarizer`), and `/tutor` (or `/tutoring-chatbot`) override automatic routing; for example, `/quiz Make 10 MCQs from the attached lectures`. The command prefix is removed from that request's tool input, but remains visible in the user's private chat history. Unsupported commands give a clear error; dedicated controls cannot be bypassed through chat.

The local text-only fallback screens out slide metadata and repetitive fragments, and it marks a sparse text summary as partial. Chat quiz requests require a working language model and grounded lecture material; an image-heavy lecture also requires visual analysis. If either is unavailable, IALP reports the limitation instead of presenting text-only cloze questions as a reliable quiz. Image-heavy slides still require human review because visual analysis can be partial.

For this prototype, the desktop launcher defaults all four LLM tools to `qwen3.5:9b` and visual lecture analysis to `qwen3-vl:8b-instruct` in Ollama. The private website owner can now switch between local models and Gemini in AI model settings; demo accounts cannot change the shared API configuration. See [HANDOVER.md](HANDOVER.md) for precedence and key-backup details. Install/start Ollama and pull both models before using local inference:

```powershell
ollama pull qwen3.5:9b
ollama pull qwen3-vl:8b-instruct
```

Other deployments may configure `IALP_LOCAL_TEXT_MODEL` and `IALP_VISION_MODEL` before launch to choose different installed models. Without the fixed text-model variable, the account-level model selector remains available for development.

Text and lecture vision can now use different providers. In the private owner's **AI model settings**, choose **Text provider → Gemini API**, then **Vision provider → Local Ollama — backend PC**, refresh the vision list, choose an installed image-capable model, and **Save text and vision settings**. The saved Gemini key is retained when its field is blank. Only verified PC-local vision models are accepted; text-only and Ollama cloud models are excluded. Shared vision settings are owner-managed, not editable by public demo users. Gemini text and the vision selection apply to all accounts; local text retains the existing account/default behavior.

With this mixed configuration, raw images are analyzed by Ollama on the backend PC, but the extracted text/diagram descriptions can be sent to Gemini as context for summaries, quizzes, grading or tutoring. This is not a fully offline mode. Keep Ollama and the PC backend running. Settings affect new ingestion; reattach previously processed files if you want them read using the new vision model. The additive database migration preserves existing keys and legacy provider behavior until an explicit vision selection is saved. The extraction cache is separated by selected vision provider/model.

IALP discovers installed models using `/api/tags` and generates schema-constrained responses through `/api/chat`. No built-in Qwen weights or GPU Python environment are needed for the Ollama generation path. Connection/output errors are reported rather than silently replacing lecture-based work with baseline text. For quizzes, only validated questions are shown; if fewer than requested pass source checks after bounded retries, the result is labelled partial with the actual count.

Ollama uses a 16,384-token context and reserves up to 2,048 output tokens by default (`IALP_OLLAMA_CONTEXT_TOKENS`, `IALP_OLLAMA_OUTPUT_TOKENS`). This allows lecture text and visual evidence to fit without cutting off the JSON answer. If Ollama reports a length stop, IALP retries once with a larger budget, capped at 32,768 context tokens and 4,096 output tokens. Quiz batches retain previously validated questions if a later batch fails. Questions are assigned distinct teaching passages across the full uploaded lectures, including later slides; repeated prompts or answer facts are excluded. Bounded top-up passes use unused passages when a question fails validation. Each lecture-based question includes a verified supporting quotation and slide/page reference, visible inside its answer details.

The default Ollama connection is `http://127.0.0.1:11434`. In a hosted deployment this is the backend computer, not the browser user's computer. Operators can configure `IALP_OLLAMA_URL`; it is not an arbitrary user-supplied URL.

Model selection changes only the four LLM tools. It does not replace dropout, originality, recommendation, adaptive difficulty, engagement, or retrieval embeddings. Documentation: [Ollama chat API](https://docs.ollama.com/api/chat), [installed models API](https://docs.ollama.com/api/tags).

## Demo accounts

| Role | Email | Password |
|---|---|---|
| Admin | `admin@ialp.local` | `Admin123!` |
| Teacher | `teacher@ialp.local` | `Teacher123!` |
| Student | `student@ialp.local` | `Student123!` |
| Academic advisor | `advisor@ialp.local` | `Advisor123!` |

Change these credentials before any real pilot. They are seeded only when the database is empty.

The login form is for IALP's own database. Do not enter MSA passwords into IALP; institutional authentication would require a separately authorized SSO integration.

## Who sees what

Each account sees only its own role's pages and tools. The API enforces the same rules (`tests/test_role_separation.py`), and the interface reads them from one place (`app/static/roles.js`).

| Role | Pages | AI tools |
|---|---|---|
| Student | Dashboard, My courses, Deadlines, Resources, Study assistant, Privacy & engagement consent | Tutor, quiz practice, slide summaries, learning path, adaptive difficulty, engagement check |
| Lecturer | Dashboard, My units, Coursework, Resources (upload), Teaching assistant, Students, Class insights | Quiz drafts, slide summaries, automated grader, originality check |
| Advisor (or a lecturer with advising permission) | Dashboard, Advisees (dropout-risk assessment for assigned students only) | Dropout predictor |
| Administrator | Dashboard, Units (create, enrol), Users (accounts, advisor assignments), Insights, Audit log | None: administrators run the site and can archive content, but do not publish coursework or use learning tools |

## Build the Windows executable

Install Node.js for the frontend checks, then run `./build.ps1`. It creates `dist-desktop/IALP.exe` after installing dependencies and passing source, frontend and Python checks. Use `-Destination dist-refactored` to make a separate review build. The executable bundles the local API and frontend. The packaged desktop database is stored persistently in `%LOCALAPPDATA%\IALP\ialp.db`; use PostgreSQL through `IALP_DATABASE_URL` for shared or production deployments.

## Model integration

The app supports lightweight local-fallback mode and model-service mode. All nine modules use strict response contracts, health endpoints, validation, persistence, and safe failure behavior. See `ARCHITECTURE.md` and `.env.example` for configuration.

Run the application, PostgreSQL, Redis, Chroma retrieval, and all nine independently health-checked module services using `docker compose up --build`. Local model ports are 8011–8020 as defined in `docker-compose.yml`.

AI-tool attachments are parsed with PyMuPDF, python-pptx, or python-docx and passed to the selected service. Course materials become bounded, topic/Bloom-tagged chunks and MiniLM embeddings in embedded Chroma; Redis caches frequent course retrievals. Scanned PDF pages use Tesseract OCR when installed.

Visual lecture enrichment is a separate local provider. The current desktop build expects `qwen3-vl:8b-instruct` in Ollama; other deployments can set `IALP_VISION_MODEL` to require a different installed variant. When a PDF page contains images (or little native text), a PPTX slide contains embedded pictures, or a DOCX contains embedded images, IALP asks the vision model for visible text and a grounded diagram description. Transparent and small slide images are placed on white and scaled for legibility. That source-labelled evidence is appended to document text before any summary, quiz, or course-material indexing. The result is cached by image hash and model, and limited to 24 images per document by default to bound processing time (`IALP_VISION_MAX_IMAGES`). The chat reports if visual analysis was unavailable or partial; native text remains usable. Set `IALP_VISION_PROVIDER=off` to disable. Native PowerPoint vector shapes are not rendered by this first local adapter, so image-heavy decks should be checked against the original slides. The provider boundary in `app/vision_gateway.py` is designed to allow an API-backed vision provider at deployment without changing the academic tools.

## Production checklist

- Replace demo credentials and use institution SSO or a hardened identity provider.
- Run PostgreSQL with backups and row-level security; use Redis for cache, rate limits, and queues.
- Store uploaded files in object storage and scan them before ingestion.
- Add Alembic migrations before evolving the schema.
- Put the API behind TLS, restrict CORS, and manage secrets outside source control.
- Connect `/metrics` and JSON logs to the institution's Prometheus/Grafana and log stack; run the included load baseline in the target environment.

See `PROPOSAL_COMPLIANCE.md` for the proposal-by-proposal status, `docs/DEPLOYMENT.md` for deployment and rollback guidance, and `docs/PERFORMANCE.md` for reproducible optimization measurements.
