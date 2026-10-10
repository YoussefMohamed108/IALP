# IALP Project Handoff Report

This is a historical implementation report. For the current state and continuation instructions as of 10 October 2026, use [HANDOVER.md](HANDOVER.md). Provider selection, chat workflows, website deployment, and validation have changed since this report.

**Project:** Intelligent Adaptive Learning Platform (IALP)
**Report date:** 2026-09-10
**Repository:** `C:\My Projects\Grad\ialp`
**Purpose:** Provide the next developer with a complete, implementation-focused record of what is in place, how to run it, what was trained, and what remains before production deployment.

## 1. Executive summary

IALP is a role-aware academic platform delivered as a FastAPI backend, responsive HTML/CSS/JavaScript interface, and Windows desktop shell. The non-AI foundation described in the proposal is implemented: account and role management, course/enrollment workflows, lecture-material distribution, coursework deadlines, advisor assignment, auditability, attachment ingestion, persistence, security controls, and deployment scaffolding are present.

All nine proposal workflows are wired through the model gateway and can run with a safe baseline or a local model/service. Several supporting models have been trained or packaged. The project is **not yet approved for unsupervised production release**: automated validation currently fails the adaptive-difficulty and engagement-detector gates, five human-validation gates are still pending, and the Kubernetes generator needs an explicit GPU deployment for the shared Qwen service.

The current recommended handoff state is **research candidate / supervised demonstration**, with the first three generative workflows usable when Qwen is active and course material is attached.

## 2. Implemented scope

### Platform and user roles

- FastAPI application with typed Pydantic contracts and modular routers/services.
- Responsive academic dashboard implemented with HTML, CSS, and JavaScript.
- Packaged Windows desktop entry point (`IALP.exe`) using the same local API.
- Role-aware access for administrators, teachers, students, and academic advisors.
- Admins can manage accounts and activation status, courses, teachers, students, audit events, and privacy controls.
- Teachers can manage their courses, enrollments, uploaded material, coursework, deadlines, and academic analytics.
- Students can access enrolled-course material, published deadlines, AI tools, progress views, and consent/privacy controls.
- Advisors can view assigned-student risk signals and intervention context.

### Academic workflows

- Course creation, teacher ownership, student enrollment, and authorization checks.
- Lecture-material upload, listing, authenticated download, archive, checksum, type and size validation.
- Supported AI attachment formats: PDF, PPTX, and DOCX.
- Coursework calendar for assignments, quizzes, and projects with due dates and publication state.
- Student-facing lecture library and deadline views.
- Advisor assignment and advisor risk dashboard.
- Persistent student model, engagement consent, progress, and audit records.

### AI integration foundation

- Nine proposal workflows are registered in `app/model_gateway.py` and exposed through `app/routers/tools.py` and `app/learning_runtime.py`.
- Gateway handles authentication, course authorization, attachment extraction, bounded context, request limits, job persistence, structured output validation, caching, and baseline fallback.
- Extracted document text is treated as untrusted prompt data and is bounded before being sent to a model.
- Model services expose `/predict`, `/health`, and `/metrics` contracts.
- Retrieval uses searchable chunks and MiniLM embeddings in Chroma; Redis is available for caching and short-lived job state.

### Security, privacy, and governance

- UUID-based storage and SHA-256 checksums for uploaded files.
- Role/course authorization enforced at the gateway boundary.
- AI services receive text and metadata rather than bearer tokens or unrestricted database access.
- AI grading requires teacher approval before consequential use.
- Originality scores are screening signals only and are never proof of misconduct.
- Dropout prediction is advisory and routed through an assigned advisor.
- Engagement detection requires consent, uses a short burst, and does not retain images.
- Privacy and audit routes are implemented for user-facing control and administrator review.

## 3. Architecture

```text
Desktop shell / browser
        |
        v
FastAPI API (auth, RBAC, courses, files, coursework, AI gateway)
        |\
        | \-- PostgreSQL (production) or local SQLite (desktop development)
        | \-- Redis cache / job state
        | \-- Chroma vector store + MiniLM embeddings
        v
Model gateway and learning runtime
        |\
        | \-- Shared phase-1 Qwen GPU server (quiz, grading, summary, tutor)
        | \-- Dropout XGBoost service
        | \-- Originality stylometry/matching service
        | \-- Path recommender + MAP/Rasch difficulty service
        | \-- Engagement R3D-18/YuNet service
        | \-- Knowledge/retrieval service
        v
Docker Compose or Kubernetes deployment
```

The shared Qwen process is intentionally lazy-loaded, thread-safe, and serialized for local GPU use. This avoids loading several copies of an approximately 8 GB model into one GPU.

## 4. Repository map

Key locations in the repository:

- `app/` – application package, routers, contracts, database access, model gateway, and learning runtime.
- `app/model_gateway.py` – model selection, service routing, fallback, validation, and attachment-aware orchestration.
- `app/routers/tools.py` – role-protected AI tool endpoints.
- `app/learning_runtime.py` – student/course learning state and AI workflow coordination.
- `ai_services/` – independently runnable model-service implementations and Dockerfiles.
- `ai_services/gpu_backend.py` – local Transformers/Qwen GPU backend.
- `ai_services/phase1_server.py` – shared Qwen server for quiz, grader, summary, and tutor.
- `data/models/` – local model bundles (ignored by Git; keep outside source control when distributing).
- `data/datasets/raw/` – acquired datasets (ignored by Git; preserve licenses and provenance).
- `data/evaluations/model_validation_report.json` – latest automated and human-validation gate results.
- `scripts/finalize_models.py` – model-bundle finalization and artifact smoke checks.
- `scripts/exe_smoke.ps1` – packaged executable smoke test.
- `desktop.py` – local desktop launcher.
- `run-gpu.ps1` – starts the shared GPU model and application sidecars; supports `-UseExecutable`.
- `Dockerfile`, `docker-compose.yml` – containerized deployment definitions.
- `deployment/DEPLOYMENT.md` – production deployment runbook.
- `deployment/k8s/generate.py` – Kubernetes manifest generator.
- `graphify-out/` – generated architecture graph (`graph.json`, `graph.html`, `GRAPH_REPORT.md`, manifest and analysis files).
- `docs/DATASET_ACQUISITION.md` – dataset provenance, licensing, and acquisition notes.
- `README.md` – quick start, demo accounts, and local operation notes.

## 5. AI module inventory

| Proposal module | Implementation path | Model/approach | Current status |
|---|---|---|---|
| Quiz generator | `app/model_gateway.py`, `tools.py`, Qwen service | Qwen3-4B with grounded course context; baseline fallback | Wired; meaningful generation requires Qwen GPU/service and attached material |
| Automated grading | Same gateway and phase-1 server | Qwen3-4B rubric-based structured grading; teacher approval required | Wired; human Pearson gate pending |
| Slide summarizer | Same gateway and phase-1 server | Qwen3-4B grounded summary from PDF/PPTX/DOCX text | Wired; human factuality gate pending |
| Dropout predictor | `ai_services` dropout service | Locally trained XGBoost + TreeSHAP | Validated candidate; advisory use only |
| Path recommender | Learning runtime/path service | Deterministic collaborative path recommendation | Wired; pilot uplift gate pending |
| Originality checker | Originality service | HC3/M4 stylometry plus PAN passage matching | Implemented and validated as screening only |
| Socratic tutoring chatbot | Tutor service + retrieval | Qwen3-4B with MiniLM/Chroma grounding and refusal on missing evidence | Wired; human relevance gate pending |
| Adaptive difficulty | Difficulty service | MAP Rasch estimation and deterministic item selection | Implemented; automated accuracy/uncertainty gate currently fails |
| Engagement detector | Engagement service | YuNet 5-landmark alignment + fine-tuned R3D-18 | Implemented; experimental, below target accuracy |

## 6. Model and artifact details

### Qwen3-4B

- Model ID: `Qwen/Qwen3-4B`.
- Pretrained weights are used unchanged; no new Qwen fine-tuning was performed.
- Used by quiz generation, automated grading, slide summarization, and Socratic tutoring.
- Loaded through Transformers in one shared, lazy/thread-safe process.
- Local GPU target tested on NVIDIA GeForce RTX 5070 Ti 16 GB.
- Typical settings: `IALP_AI_BACKEND=baseline|gpu|transformers`, `IALP_AI_DEVICE=cuda`, maximum input 8192 tokens, maximum new tokens 1536.
- Current loader does not implement quantization. An 8 GB deployment therefore needs a smaller/quantized model profile or API-backed generation.
- If Qwen is inactive or no document is attached, the UI correctly reports that a meaningful grounded result cannot be produced; baseline output must not be mistaken for model output.

### Dropout predictor

- Data: UCI Student Dropout and related institutional feature preparation.
- Artifact: `data/models/dropout/model.ubj`.
- XGBoost metrics: F1 **0.8702**, precision **0.8671**, recall **0.8732**, ROC-AUC **0.9502**, PR-AUC **0.9464**.
- Native TreeSHAP explanations are available.
- Protected demographic attributes are excluded from predictive features.

### Originality checker

- Data: HC3/M4 stylometry and PAN-PC-11 passage-matching evaluation.
- Academic held-out metrics: accuracy **0.8091**, F1 **0.7674**, precision **0.9820**, recall **0.6297**, ROC-AUC **0.9758**, Brier **0.0846**.
- PAN passage matching: precision **1.0000**, recall **0.7933**, F1 **0.8848**.
- Use only as a review aid. Do not automatically accuse, fail, or discipline a student.

### Engagement detector

- Pipeline: YuNet five-landmark face alignment followed by Kinetics-pretrained R3D-18 fine-tuned on official DAiSEE splits.
- Input: consented eight-frame burst; images are not retained.
- Bundle: `data/models/engagement/model.pt`, `model.ts`, `metadata.json`, and `face_detection_yunet_2023mar.onnx`.
- Metadata version: `daisee-r3d18-k400-yunet-1.0.0`.
- Test accuracy **0.5293**, balanced accuracy **0.3006**, macro-F1 **0.3013**; per-class recall `[0, 0.1235, 0.6726, 0.4062]`.
- It exceeds the majority baseline **0.5183** but is below the external reference target **0.6359**.
- Assistive/research use only; never use for grading, discipline, attendance, access, or high-stakes decisions.

### Embeddings, recommendation, and difficulty

- `all-MiniLM-L6-v2` is used for retrieval, originality features, and tutoring context; the local artifact is approximately 90.9 MB.
- Path recommendation and adaptive difficulty currently use deterministic collaborative logic and MAP Rasch estimation; they are not newly trained neural models.
- A tested R(2+1)D engagement candidate was not promoted (accuracy **0.4963**, balanced accuracy **0.3017**, macro-F1 **0.2907**).

## 7. Data acquired and provenance

The acquisition work is documented in `docs/DATASET_ACQUISITION.md`. Raw data is intentionally ignored by Git and should remain local or in approved private storage.

- SciQ – science question answering.
- ASAP2 – automated assessment/grading research.
- SciTLDR – scientific summarization.
- UCI Student Dropout and OULAD – learner risk/progression features.
- EdNet KT1–KT4 plus contents and XES3G5M – knowledge tracing/recommendation.
- PAN-PC-11, M4, HC3, and RAGTruth – originality, authorship, and grounded-generation evaluation.
- BEIR SciFact – retrieval evaluation.
- DAiSEE – engagement research dataset; research-only restrictions apply and it must not be redistributed.
- FoundationalASSIST access is now available to the owner, but it is optional rather than required by the current implementation. It is useful only for a future learned knowledge-tracing extension; review its CC BY-NC 4.0 terms and potential free-text PII before use.
- Institutional data belongs under `data/institutional/`, must be de-identified, access-controlled, and never committed.

## 8. Validation and test evidence

- Earlier full automated test run: **57 passed**, 7 warnings (FastAPI/httpx and joblib/NumPy deprecations), approximately 29 seconds.
- `scripts/finalize_models.py` completed successfully for **six model bundles**; all artifact smoke checks passed.
- PyInstaller rebuild completed successfully and produced `dist/IALP.exe`.
- `scripts/exe_smoke.ps1` passed.
- Latest validation file: `data/evaluations/model_validation_report.json` (generated 2026-08-20).
- Overall release decision: `not_ready_for_final_deployment`; approval flag is false.
- Automated failures: `adaptive-difficulty` and `engagement-detector`.
- Pending human gates:
  1. Professor approval of at least 80% of 100 blind quiz questions.
  2. Pearson correlation of at least 0.80 on 200 human-scored grading submissions.
  3. At least 10% quiz-score uplift in a four-week path-recommendation A/B pilot.
  4. At least 0.85 student relevance rating for tutoring sessions.
  5. Professor factuality score of at least 4/5 for summaries with zero critical unsupported claims.
- Adaptive difficulty currently reports standard error **0.534522** after 10 items versus a target below **0.30**. With prior variance 1 and only 10 Rasch items, the theoretical best-case standard error is approximately 0.5345; the gate or estimation design must therefore be revisited rather than hidden.

## 9. Running the project

### Local development

```powershell
cd "C:\My Projects\Grad\ialp"
python desktop.py
```

API documentation is available at `http://127.0.0.1:8765/api/docs` when the API is running.

### GPU/Qwen mode

```powershell
cd "C:\My Projects\Grad\ialp"
.\run-gpu.ps1
# or, for the packaged desktop route:
.\run-gpu.ps1 -UseExecutable
```

The machine needs a compatible NVIDIA driver, CUDA-enabled PyTorch, and enough VRAM/RAM for the selected model. The application can still run in baseline mode for UI and workflow testing.

### Container deployment

```powershell
docker compose up --build
```

Compose includes API, model sidecars, PostgreSQL, and Redis. Generative services default to safe baselines unless the Qwen artifact and GPU runtime are mounted/configured. Read `deployment/DEPLOYMENT.md` before staging or production use.

## 10. Configuration and operational notes

- `IALP_AI_BACKEND`: `baseline`, `gpu`, or `transformers`.
- `IALP_AI_DEVICE`: normally `cuda` for local GPU or `cpu` for fallback.
- `IALP_MODEL_MODE`: `service` for sidecar deployment; local mode is suitable for development.
- `IALP_DATABASE_URL`: SQLite by default for desktop; set a PostgreSQL URL in production.
- Model-service URLs are configured through the environment values in `docker-compose.yml`.
- Keep secrets outside source control and use a secret manager in production.
- Model weights and raw datasets are not intended to be committed to Git.
- Demo accounts in `README.md` are for local development only and must be changed before any pilot.

## 11. Known limitations and risks

1. **Qwen deployment:** Kubernetes generation does not yet define a dedicated shared `phase1_server` GPU deployment, node selector/tolerations, model volume, or internal-only service. Add these before production GPU deployment.
2. **8 GB hardware:** the current Qwen3-4B loader is not quantized. Use a smaller/quantized Qwen profile, CPU/offload strategy, or an API provider for an 8 GB target.
3. **Engagement accuracy:** the promoted DAiSEE model is below the stated external reference and has zero recall for one class. Keep it experimental and improve data balance/calibration before any broader pilot.
4. **Adaptive difficulty gate:** current Rasch uncertainty target is incompatible with the existing item count/prior; redesign the measurement plan or revise the acceptance criterion with documented justification.
5. **Human validation:** five gates remain unexecuted, so model quality and educational benefit are not yet evidenced in the target institution.
6. **Baseline semantics:** baseline responses are deterministic placeholders and must be clearly labeled in the UI and reports.
7. **Production hardening:** complete SSO/secret rotation, managed object storage, database backup/restore drills, TLS/ingress, network policies, observability alerts, and load testing.
8. **Dataset governance:** verify each license, retention rule, and institutional consent before redistribution or external hosting.
9. **Uncommitted worktree:** the repository contains existing modified and untracked files from the implementation history. Preserve them; review and commit intentionally rather than resetting the worktree.

## 12. Recommended next objectives

### Priority 1 – release gates

- Run the five human-validation studies and attach signed evaluation summaries.
- Fix or formally re-specify the adaptive-difficulty uncertainty gate.
- Improve engagement with class balancing, augmentation, calibration, temporal sampling, and subject-independent validation; rerun the validation stage.

### Priority 2 – deployment readiness

- Add a GPU-aware Kubernetes manifest for `phase1_server` and document model-volume provisioning.
- Decide on the supported hardware profile: 16 GB local GPU, or an 8 GB quantized/smaller model profile.
- Configure managed PostgreSQL, object storage for materials, Redis, TLS, secrets, backups, and monitoring.
- Run load, failure-recovery, authorization, and security regression tests in a staging environment.

### Priority 3 – academic pilot and polish

- Conduct a supervised teacher/student pilot with consent and feedback capture.
- Verify attachment parsing on representative institutional PDFs, PPTX, and DOCX files.
- Complete UI copy and accessibility review, especially status labels for baseline versus GPU generation.
- Replace demo credentials and document support/operations procedures.

### Optional research extensions

- Evaluate FoundationalASSIST as an additional knowledge-tracing source after license/PII review.
- Compare a quantized Qwen variant or hosted API against local Qwen for latency, cost, privacy, and quality.
- Add learned knowledge tracing only if the proposal scope and validation budget support it.

## 13. Handoff checklist

- [ ] Read `README.md`, `docs/DATASET_ACQUISITION.md`, and `deployment/DEPLOYMENT.md`.
- [ ] Inspect `data/evaluations/model_validation_report.json` before changing model gates.
- [ ] Confirm whether raw datasets and model artifacts are available in the handoff environment.
- [ ] Run the automated test suite and packaged executable smoke test.
- [ ] Start baseline mode and verify each role dashboard and core academic workflow.
- [ ] Start GPU mode and verify attachment-grounded quiz, grading, summary, and tutor flows.
- [ ] Review and commit the existing worktree changes deliberately.
- [ ] Track model-version, dataset-license, and validation changes in the project documentation.

## 14. Bottom line

The application foundation and model-integration architecture are substantially complete through the pre-deployment stage. The next developer should focus on evidence and hardening—not rebuilding the platform: complete human validation, resolve the two automated model gates, add the missing Kubernetes Qwen GPU deployment, choose the final hardware/API strategy, and execute a controlled institutional pilot.
