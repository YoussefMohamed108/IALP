# IALP developer handover

Updated: **14 October 2026**. Repository: [YoussefMohamed108/IALP](https://github.com/YoussefMohamed108/IALP), branch `main`.

This guide retains older compatibility paths below. For the current desktop/shared-campus release, start with [DESKTOP_SUPABASE_RELEASE.md](docs/DESKTOP_SUPABASE_RELEASE.md) and [the refactoring report](docs/CODE_REFACTORING_2026-10-14.md). [PROJECT_HANDOFF_REPORT.md](PROJECT_HANDOFF_REPORT.md) records an earlier stage. The application is a graduation-project prototype, **not a certified institutional production system**.

## Current continuation notes — 14 October

- Public website: [ialpgrad.vercel.app](https://ialpgrad.vercel.app/), a static project/download/hardware guide with no PC backend rewrite. The older `ialp-seven` address is historical.
- Desktop: the new release source uses local Ollama or each local account's Gemini key, independently selectable text/vision providers, temporary AI-chat attachments and private local history. Trained specialist runtimes/weights remain separate from the EXE and Git checkout.
- Supabase: a separate shared-campus workspace uses Administrator, Lecturer and Student; advising is an assigned lecturer permission. Campus records are not yet a full replacement for local AI-course context. Do not claim a completed academic-data migration.
- Refactor: shared generation/grounding, summary generation, chat routing, course guards and four frontend helper modules now have explicit boundaries. See the refactoring report for import compatibility, source checks, cleanup recovery and unchanged model hashes.
- Engagement: completed DAiSEE/CMOSE/R3D/VideoMAE/facial-sequence studies and their source are included as research evidence, not as successful replacements. The active model was retained; target accuracy was not reached. Human review and the paired participant uncertainty gate still matter. Read the dated results before running another study.
- Fresh source setup: install `requirements-test.txt` and Node.js, then run `python scripts/check_source.py` and `python -m pytest tests -q`. Optional training tests skip without the engagement runtime; this is explicit, not a claim that absent runtimes were validated. Full development-machine checks also run with the existing GPU environment.
- Latest security-patched EXE: `dist-refactored/IALP.exe`, 77,895,244 bytes, SHA-256 `bc4fadba2ef31fe1db6a91ebd245cd686ec1ee240a0586c2f9fb0ca96d04608f`. It uses cryptography 50.0.2 and preserves legacy encrypted-token compatibility. EXEs, datasets, credentials and checkpoints are intentionally not Git-tracked.
- The PC-tunnel website, private-owner browser settings and four-role descriptions below describe earlier compatibility modes. Follow the current release notes rather than redeploying those over the static guide.

## 1. What the next developer inherits

The platform and nine AI workflows are implemented. The most recent work added a course-scoped chat workspace, multi-tool requests, lecture-image understanding, stronger output validation, progress/cancellation, persistent conversations and personalization, copyable responses, study-experience improvements, a PC-backed Vercel website, a connection launcher, Gemini configuration, and switching back to local models.

The immediate objective is to reproduce this state on the collaborator's machine, review the remaining quality/security gates, and continue development without losing the existing private data or encrypted API configuration. Do not assume cloning the source restores accounts, courses, trained models, API keys, or live hosting credentials.

### Historical PC-tunnel deployment state (10 October)

- The website address is [ialp-seven.vercel.app](https://ialp-seven.vercel.app/).
- The established deployment is a Vercel frontend using a temporary Cloudflare HTTPS tunnel to a FastAPI backend on the owner's PC. Its availability depends on that PC, network, backend, and tunnel.
- Local Ollama and Gemini API generation are both supported. Gemini moves generation to Google's API; **it does not move this application's backend or database off the PC**.
- Supabase cloud migration scaffolding exists, and a separate IALP project/schema/private bucket was provisioned during the earlier cloud preparation. The live website has not been cut over to a persistent cloud Python backend. Railway/cloud hosting remains a separate decision and deployment task.
- No live service was restarted or redeployed for this GitHub snapshot. Runtime provider selections are private database state and can change independently of source control.

## 2. Repository map and request flow

```text
Browser / pywebview desktop
    -> HTML, CSS, JavaScript in app/static
    -> FastAPI routers: authentication, course access, chat and AI tasks
    -> document ingestion + authorized course retrieval
    -> model gateway + structured contracts + evidence validation
    -> Ollama / Gemini / independent model services
    -> persisted jobs, chat messages, student state and audit records

Current website: browser -> Vercel static guide / EXE download
Historical portal: browser -> Vercel /api rewrite -> Cloudflare tunnel -> PC API
```

| Location | Responsibility |
|---|---|
| `app/main.py`, `app/config.py` | API setup, routes and process-start configuration |
| `app/models.py`, `app/database.py`, `app/migrations.py`, `app/seed.py` | Relational models, sessions, additive migration and safe account bootstrap |
| `app/access.py`, `app/dependencies.py`, `app/security.py` | Role/course authorization, password/session handling |
| `app/routers/assistant.py`, `app/assistant_memory.py` | Intent/slash routing, conversations, attachments and per-user preferences |
| `app/routers/web_tasks.py`, `app/ai_progress.py` | Website queue, progress, cancellation and restart failure handling |
| `app/model_gateway.py`, `app/learning_runtime.py` | Tool orchestration, model contracts and learning state |
| `app/document_ingestion.py`, `app/vision_gateway.py` | Native extraction, OCR hooks, visual evidence and caching |
| `app/llm_preferences.py`, `app/cloud_ai.py`, `app/routers/llm_settings.py` | Local selection, Gemini configuration, key ownership and encryption |
| `app/cloud_storage.py`, `app/knowledge_gateway.py` | Storage adapters and course-scoped retrieval |
| `app/static/` | Portal, chat, specialized-tool controls and result presentation |
| `ai_services/` | Shared LLM tasks plus independently runnable non-LLM services |
| `desktop.py`, `IALP.spec`, `build.ps1` | Desktop startup, background sidecars and Windows packaging |
| `scripts/web_backend.py`, `scripts/tunnel_launcher.py` | Separate PC website instance and one-click connection |
| `deployment/cloud/`, `scripts/cloud_backend.py` | Persistent cloud API and Supabase preparation, not completed live cutover |
| `scripts/train_*.py`, `scripts/evaluate_*.py` | Reproducible model training/evaluation entry points |
| `tests/`, `.github/workflows/ci.yml` | Regression checks and Windows CI/build workflow |

For detailed architecture and proposal mapping, see [ARCHITECTURE.md](ARCHITECTURE.md) and [PROPOSAL_COMPLIANCE.md](PROPOSAL_COMPLIANCE.md). Those documents' completion statements concern implemented workflows, not all research targets or real-world pilot outcomes.

## 3. Accounts and academic workflows

- **Admin:** provisions accounts, assigns lecturers, manages units and participants, and accesses administrative/audit controls. This is not university SSO.
- **Teacher/lecturer:** manages assigned units, uploads/publishes lecture resources, enrolls existing students, schedules coursework/deadlines, and reviews staff-only AI results.
- **Student:** sees enrolled units and published resources/deadlines, uses permitted learning tools and private chat, and controls optional engagement consent.
- **Academic advisor:** accesses assigned students and permitted risk/support workflows. This is an additional project support role, not a claim about MSA's internal staff hierarchy.
- **Private website owner:** an admin designated to manage shared AI provider/API-key configuration. The normal public demo Admin is not the key owner.

The UI follows the supplied MSA/Moodle-style references: Home/Dashboard/My courses, course cards, course units, calendar/timeline and resource/activity grouping. It does not authenticate against MSA or import MSA records.

The schema includes users/sessions, courses/enrollments, academic activities, documents/chunks, advisor assignments/risk assessments, AI jobs/attachments, chat conversations/messages/preferences, LLM preferences, encrypted cloud settings, student/concept state, learning interactions, recommendation events, tutor history, adaptive responses, engagement observations, experiment assignments, feedback, resource visits and audit records. Study `app/models.py` and the routers before changing ownership semantics. Keep migrations additive and back up the selected database first.

## 4. Nine tools: implementation and honest boundaries

| Tool / slug | Current approach | Access / caution |
|---|---|---|
| Quiz generator / `quiz-generator` | LLM JSON output, varied source passages, supporting quotations, duplicate/source checks, bounded batch top-ups | Admin, teacher, student; unsupported items are not displayed as validated questions |
| Automated grader / `automated-grader` | LLM rubric-level scoring and explanations | Admin/teacher; requires human approval, not an authoritative final grade |
| Dropout predictor / `dropout-predictor` | Locally trained UCI XGBoost candidate with explainability; OULAD research pipeline retained | Assigned advisor workflow; never an automatic restriction or disciplinary decision |
| Learning path / `path-recommender` | Concept gaps, prerequisites and course-scoped peer/collaborative outcomes | Admin/teacher/student; recommends, does not hide published material |
| Originality / `plagiarism-detector` | Lexical/semantic source matching plus a trained HC3/M4 screening classifier | Admin/teacher; similarity or AI-writing likelihood is not proof of misconduct |
| Socratic tutor / `tutoring-chatbot` | Authorized retrieval, bounded evidence, citations and hints with selected LLM | Admin/teacher/student; insufficient evidence must be disclosed |
| Adaptive difficulty / `adaptive-difficulty` | MAP Rasch ability estimation and next-item selection | Admin/teacher/student; research assumptions need review |
| Engagement / `engagement-detector` | Behavioral signals plus an opt-in DAiSEE temporal vision candidate | Student consent; experimental, never grading/attendance/discipline |
| Slide summarizer / `slide-summarizer` | Text + visual evidence, validated structured summary, points, cards and citations | Admin/teacher/student; incomplete extraction and partial results are disclosed |

### Trained versus pretrained

Qwen, Ollama-hosted language/vision models, Gemini, and MiniLM embeddings are pretrained models/providers, not newly trained IALP language models. Local training exists for dropout, the originality AI-text classifier, and engagement fine-tuning. The path and Rasch engines are algorithms, not newly trained neural networks.

See [docs/MODEL_RELEASE.md](docs/MODEL_RELEASE.md), [docs/DROPOUT_EARLY_WARNING.md](docs/DROPOUT_EARLY_WARNING.md), and [docs/ORIGINALITY_CHECK.md](docs/ORIGINALITY_CHECK.md) for measured provenance and evaluation details. Their metrics are historical public-dataset results, not guarantees for an institution or a fresh retraining. The release record explicitly keeps engagement experimental and identifies an unmet adaptive-difficulty uncertainty target. Earlier MobileNetV3 notes in [docs/REMAINING_AI_MODULES.md](docs/REMAINING_AI_MODULES.md) predate the R3D-18 candidate; the release record is the later source for engagement status.

## 5. Chat, attachments and quality controls

- Automatic chat routing covers tutoring, summaries and quizzes. `/tutor`, `/summary`, `/quiz` and documented aliases force selection. A combined summary-and-quiz request uses the same lecture evidence and displays both outputs. Shared local inference may serialize actual model calls to avoid GPU contention.
- Grading, originality, path, difficulty, engagement and advisor risk retain structured dedicated controls beside the chat; they are not unrestricted slash-command shortcuts.
- Conversations and preferences belong to the signed-in user; course authorization still applies. Personalization uses conversation/context and saved learning preferences, not model fine-tuning or cross-user memory. The UI supports history, response copying and visible tool labels.
- PDF/PPTX/DOCX attachments and selected authorized course resources are extracted and source-labelled. Uploaded originals are size/type checked, UUID-stored and checksummed. Scanned-PDF OCR depends on an installed Tesseract executable.
- The vision adapter describes selected embedded pictures/pages and appends evidence before summarization, quiz generation or indexing. Visual caching is by image/model; extraction caching also avoids repeated work. The default vision limit is bounded, so not every image in a large deck is necessarily analyzed.
- Native PowerPoint vector shapes are not fully rendered by the initial image adapter. Equations, diagrams and coordinate-system statements still require human checks against the original slides.
- Quiz generation preserves valid items across batches, rejects repeated/unsupported facts, and retries with bounded unused evidence. If 10 are requested but only 7 validate, the honest result is 7 with a partial label—not three invented fillers. A targeted retry can request remaining items.
- Summary validation checks quoted evidence, source references, numbers, supported concepts and duplicate/fragmentary content. Bounded repairs retain valid parts. Provider quota/model/access failures are surfaced safely instead of all being mislabeled as grounding failures.
- Website tasks are admitted immediately and polled for progress/results. Cancellation is cooperative; an already-running model call may finish before cancellation takes effect. A restart fails interrupted work for explicit resubmission; it does not resume an in-memory queue.

## 6. Local versus Gemini configuration

Open **AI tools -> AI model settings (gear)** as the private owner. In public website mode the default owner email is `owner@ialp.local`; obtain its password privately from the current maintainer. The PC bootstrap stores it in `deployment/private/owner-login.json`, which is deliberately not in Git.

**Ollama:** choose an installed chat model and apply. Saving a validated owner local selection disables Gemini server-wide but retains the encrypted key and API model IDs. The owner's text selection overrides the fixed local default for that account. Other accounts use their applicable local defaults. Local lecture vision uses the configured `IALP_VISION_MODEL`; selecting a different text model does not automatically replace it.

**Built-in Qwen:** this is the separate Transformers/CUDA service, not a Qwen model installed in Ollama. It requires its own runtime/artifacts/service. Choose Ollama for Ollama-installed Qwen.

**Gemini API:** save the API configuration to re-enable shared Gemini text and vision for all accounts. A blank key field retains an existing saved key; entering a new key replaces it for new requests. Existing in-flight work can retain its original provider. Demo accounts cannot pause Gemini or read/replace the owner's key.

Keys are server-only and encrypted using Fernet. **The database and its stable encryption key must be backed up/transferred together.** On the PC website the key is in `deployment/private/model-settings.key`; cloud hosting must inject `IALP_SETTINGS_ENCRYPTION_KEY` privately. Replacing that cipher key breaks decryption of saved API keys. Never commit `.env`, cipher keys, private account files or provider tokens.

An environment `GEMINI_API_KEY` alone does not select Gemini; use the owner configuration or `IALP_LLM_PROVIDER=gemini` when no saved settings override it. The saved database record takes precedence over environment defaults. The key/model test button checks access to model metadata, not generation quota or output quality.

The last owner-approved live generation check used **Gemini 3.5 Flash-Lite** for text and vision after the previous selections failed availability/quota checks. Source defaults and older documents still mention `gemini-3.5-flash`; do not assume that default is the saved live selection or universally available. Model IDs are editable and depend on the API account. No API key is included here.

## 7. Fresh-clone setup and packaging

Run from the repository root on Windows. Python 3.13 is the current local base runtime; Node.js is required for UI checks and Vercel CLI. Git, Ollama and Cloudflared are separate installations. The desktop needs the platform webview runtime. Specialist model dependencies are split into `requirements-*.txt`; review CUDA/CPU variants before installing them.

```powershell
git clone https://github.com/YoussefMohamed108/IALP.git
Set-Location IALP
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-build.txt
.\.venv\Scripts\python.exe desktop.py
```

This starts the platform but does not download trained artifacts. `.env.example` documents environment variables; the Python configuration reads the process environment, so copying that file to `.env` is not by itself an environment-loading mechanism. Set variables in PowerShell or the service host before starting the process.

For the standard local LLM configuration:

```powershell
ollama pull qwen3.5:9b
ollama pull qwen3-vl:8b-instruct
# Start Ollama if it is not already running, then launch IALP.
```

`desktop.configure_local_models()` applies those defaults without replacing explicitly supplied environment overrides. Use `IALP_LOCAL_TEXT_MODEL`, `IALP_VISION_MODEL` and `IALP_OLLAMA_URL` for developer/operator overrides. Ollama's loopback address refers to the backend machine, not the visitor's browser. See [README.md](README.md) for context/output budgets and [docs/PHASE1_AI_MODULES.md](docs/PHASE1_AI_MODULES.md) for the legacy GPU service.

To enable trained sidecars, install their relevant requirement files and securely restore the expected artifact directories under `data/models/`, or regenerate them using the dataset/training documents. Startup discovery expects a source checkout with `.venv/Scripts/python.exe`. Optional services/artifacts missing from a new clone do not become trained models through fallback behavior.

```powershell
# Desktop shell; weights stay outside the EXE.
.\build.ps1
# Website connector launcher; run alongside the source checkout.
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --name IALP-Connect-Website --distpath dist-tools --workpath build/tunnel-launcher --specpath build/tunnel-launcher scripts/tunnel_launcher.py
```

The current connector name is `dist-tools/IALP-Connect-Website.exe`; an older `IALP-Start-Website.exe` may exist on the original PC but is not the preferred build. The connector is **not portable by itself**: it requires the checkout, `.venv`, Node/npm, Cloudflared and authorized Vercel project link. All EXEs/build outputs are excluded from Git; build locally or use a verified release/CI artifact.

## 8. Runtime data, ports and private transfer

| Instance/service | Default location or port |
|---|---|
| Source desktop API | `127.0.0.1:8765`, root `ialp.db`, `data/uploads/` |
| Packaged desktop data | `%LOCALAPPDATA%/IALP/ialp.db` and its uploads |
| PC website API | `127.0.0.1:8876`, `deployment/private/website.db`, `deployment/private/uploads/` |
| Website retrieval index | Dedicated port `8029`, `deployment/private/vector_store/` |
| Ollama | `127.0.0.1:11434` |
| Legacy shared Qwen | `127.0.0.1:8010` |
| Dropout / originality / path / difficulty / engagement / desktop knowledge | `8014 / 8015 / 8016 / 8017 / 8018 / 8019` |

Desktop and website accounts, chats, courses and retrieval indexes are separate. Some model services can be shared; avoid shutting down a process another instance relies on during inference. Never reuse a course index between unrelated databases just because their numeric course IDs overlap.

Transfer these privately only if the new maintainer actually needs them:

- Selected database plus uploads; take a consistent backup while writes are stopped, rather than copying an actively changing SQLite database alone.
- The matching encryption key and owner credentials through a secure channel.
- Trained weights and metadata, the model registry/evaluation records, embeddings and required face-detector artifacts. Verify checksums from the model-release process; do not load untrusted pickle/joblib files.
- Datasets only under their licenses/gated-access terms. See [docs/DATASET_ACQUISITION.md](docs/DATASET_ACQUISITION.md). Each collaborator may need their own approved dataset access.
- A deliberate Vercel project link and private CLI sign-in. Do not share reusable account tokens in Git.

Git excludes databases, `.env`/key files, `data/`, `deployment/private/`, generated Vercel frontend, EXEs/builds, extraction-test uploads, `tmp/`, `output/` and generated Graphify caches. Local reports/screenshots, lecture outputs and survey/literature exports remain on the original machine. Their reproducible scripts are included; survey inputs and generated documents are not silently published. Use only genuine survey findings in academic reports.

## 9. Website startup and tunnel troubleshooting

See [deployment/WEBSITE.md](deployment/WEBSITE.md) for the full runbook. After a PC restart, start Ollama if using local inference, then run the connector or:

```powershell
.\.venv\Scripts\python.exe -u scripts/tunnel_launcher.py --headless
```

The launcher verifies process identity before reuse, starts the website backend and temporary tunnel if needed, builds an allowlisted static frontend, and deploys/reconnects the existing Vercel project. It does not kill unrelated processes, start Ollama, change power settings, purchase a domain, or enable a paid plan. Closing its window after successful connection leaves the background backend/tunnel running.

A fresh clone lacks `deployment/web-site/.vercel/project.json`. An authorized maintainer must link that generated frontend folder to the **existing `ialp` project in its owning team**, not deploy the repository root or accidentally create a second project. The launcher reads the linked team ID rather than a hard-coded team slug. Authenticate privately with the Vercel CLI when required.

If the static page loads but login/AI fails, check the PC backend `/api/health`, then the tunnel, then the Vercel rewrite. The private `launcher.log`, process records and tunnel logs distinguish these stages. Do not paste private logs unredacted. A healthy backend/tunnel does not prove Vercel deployment succeeded. A transient Vercel authorization failure occurred on the first reconnect on 8 October; the same authorized deployment succeeded on retry. Its root cause was not conclusively established, and no new automatic retry fix is claimed here.

The temporary hostname changes on restart. The launcher updates the frontend proxy, but the PC must remain awake/online. There is no permanent tunnel or always-on guarantee, and the `vercel.app` frontend domain cannot simply become the PC's Cloudflare tunnel domain.

Testing presets are intentionally public demo credentials. Their buttons populate the login form; they are not university authentication. If `demo_access` is enabled in private web settings, anyone with the URL can use the demo roles, including the normal Admin. Before inviting real users, disable demo mode, rebuild without demo presets, restart, and verify demo-account deactivation and account protections. Keeping the GitHub repository private does not make the website private.

## 10. Verification for this snapshot

Executed on 10 October 2026 against disposable test storage, not the live website database:

- **252 Python tests passed**, with seven dependency deprecation warnings (Starlette/httpx and joblib/NumPy).
- An exported **source-only checkout passed 251 tests with one artifact-dependent test skipped**. This used the existing Python environment but none of the private databases or trained artifacts in the working checkout; it is not a claim that a new dependency installation was tested.
- **Five JavaScript test files passed:** result rendering, copying, progress/saved lectures, owner Gemini/local selection, and study-experience UI checks.
- Python compilation of app/services/scripts/deployment/desktop and JavaScript syntax checks passed.
- Repository candidate secret checks found no actual provider/private credentials; flagged generic matches were runtime expressions, published demo presets or explicit test placeholders. Private runtime directories are excluded from publication.

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=short
node --test tests/ai_result_ui.test.cjs tests/chat_copy_ui.test.cjs tests/chat_progress_ui.test.cjs tests/gemini_settings_ui.test.cjs tests/study_experience_ui.test.cjs
node --check app/static/app.js
node --check app/static/chat-output.js
.\.venv\Scripts\python.exe -m compileall -q app ai_services scripts deployment desktop.py
```

The Python count above includes optional local artifact checks present on the owner's PC. A source-only clone can skip artifact-dependent checks. `tests/conftest.py` redirects storage before application imports and clears ambient cloud credentials; do not remove that isolation.

Browser/EXE/live-model validation scripts are separate integration checks. Some expect the original PC paths, lectures, running services, demo mode or private owner files; review and parameterize them before use. Live scripts can create accounts/courses, upload documents and consume API quota; do not run them against the shared deployment without owner authorization. The Oct 6 Gemini lecture-summary check was a live smoke test, not a new scientific benchmark. No paid generation, retraining, Docker build or fresh EXE build was needed for this repository update.

For model artifacts, after restoring dependencies/data, use `scripts/finalize_models.py`, `scripts/validate_models.py`, and the relevant GPU/service smoke scripts. These have prerequisite artifacts and some regenerate files; read them first. CI supplies a Windows test/build workflow, but its remote result must be checked after pushing rather than inferred from local success.

## 11. Remaining work, in priority order

1. **Reproduce and back up:** complete a clean-clone setup, separately restore only necessary private artifacts, confirm provider selection and verify database/upload/key recovery. Establish repeatable dependency/artifact version records.
2. **Finish quality validation:** assess all nine modules with a held-out, permissioned institutional workload and human rubrics. Engagement has not reached the external research gate; do not present it as reliable. Review adaptive-difficulty assumptions/targets with the supervisor. Check originality false positives, dropout calibration/fairness and grading agreement.
3. **Improve document coverage and latency:** test real multi-lecture quizzes/summaries/tutoring, including diagram-only and vector-heavy slides. Measure cold/warm extraction, vision and inference separately. Preserve grounding/partial labels while tuning budgets, batching and caches; a larger model is not automatically faster.
4. **Complete full-cloud migration only when chosen:** deploy and validate a persistent Python backend, connect Supabase Postgres/private storage, run trained CPU services with private artifacts, test recovery/permissions and explicitly cut over Vercel. See [deployment/cloud/README.md](deployment/cloud/README.md). Supabase preparation alone is not a host for the current Python/PyTorch stack.
5. **Harden before real users:** remove demo exposure, review identity/session/key management, upload scanning, data retention, backups, access/fairness and provider data terms. Institutional SSO is not implemented. Avoid real student records during testing.
6. **Plan durable operations:** queues, admission, rate limits and cancellation are process-local. Keep one API worker/instance in the current design; introduce durable distributed workers before multiple replicas. Add stable hosting/tunnel, monitoring, restore drills and controlled schema migration.
7. **Academic completion:** real pilot outcomes, teacher/advisor review, subgroup analysis and supervisor acceptance are pending; functional integration tests cannot establish those claims. Keep literature/survey evidence genuine and separate from implementation completion.

## 12. Continuation guidance

Before edits, inspect Git status and preserve unrelated work. Follow authorization in the access layer rather than trusting frontend visibility. Do not relax source validation just to reach a requested question count. Keep model/provider boundaries so an API migration does not discard the independent trained services. Run isolated tests before packaging; review staged files for credentials, personal data and large artifacts before pushing.

Useful available development skills, if the next environment provides them: `systematic-debugging` for reproducible failures, `env-secrets-manager` for credential/configuration review, `supabase` for the controlled cloud migration, and `handoff` when updating this continuation record. Read their instructions before using them. Optional code graphs can be regenerated with Graphify; the ignored graph outputs are not the source of truth.

The existing documentation index is [README.md](README.md), [OPERATIONS.md](OPERATIONS.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/PERFORMANCE.md](docs/PERFORMANCE.md), [deployment/WEBSITE.md](deployment/WEBSITE.md), and [deployment/cloud/README.md](deployment/cloud/README.md). Update this guide when the deployment/provider state changes so a future maintainer is not handed a historical assumption as a current fact.
