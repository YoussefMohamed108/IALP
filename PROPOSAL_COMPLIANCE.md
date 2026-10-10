# Proposal implementation matrix

This matrix distinguishes implemented application infrastructure from the nine AI modules and from research/pilot outcomes that require real users, trained models, or deployed infrastructure.

| Proposal area | Status | Evidence |
|---|---|---|
| Admin, teacher, student, advisor RBAC | Implemented | Server-side role checks, course/enrollment scope, advisor assignments, automated authorization tests |
| Accounts, courses, enrollments | Implemented | CRUD APIs, audit events, university-style portal |
| Lecture material library | Implemented | PDF/PPTX/DOCX/TXT upload, checksum, authenticated download, archival |
| Course knowledge ingestion | Implemented | Immediate extraction, topic/Bloom tagging, MiniLM embeddings in embedded Chroma, Redis-cached semantic search, bounded lexical degradation |
| Assignments, quizzes, projects, deadlines | Implemented | Published/draft coursework and teacher archival; Phase 1 quiz generation and grading candidates require teacher review |
| Nine model integration boundaries | Implemented | Stable tool catalog, role scopes, attachment context, service URLs, persistence, timeout/fallback |
| Nine model algorithms/training | Implemented as release candidates | Qwen3-4B grounded generation; XGBoost/TreeSHAP dropout; PAN/HC3/M4 originality; collaborative learning paths; Socratic MiniLM/Chroma RAG; MAP Rasch adaptation; DAiSEE MobileNetV3 plus behavioral engagement fusion |
| Risk privacy | Implemented | Only assigned advisors receive numeric dropout risk; admin/teacher/student payloads are redacted |
| Engagement consent | Implemented | Student-only opt-in/out gate, one-frame capture, no image persistence, calibrated low-confidence vision fusion, behavior-only degradation |
| Security and auditability | Implemented for local/staging | Hashed sessions, expiry, upload limits, CSP/security headers, rate limits, audit log, request IDs |
| Observability and resilience | Implemented | Database health, nine service states, Prometheus metrics, JSON logs, safe model-service fallback |
| Windows application | Implemented | PyInstaller build and persistent local data directory |
| Container/shared database profile | Implemented as deployment scaffold | Docker Compose for API, PostgreSQL, Redis, Chroma, and nine services; Kubernetes generator with probes, limits, rolling updates and HPA; environment-owned ingress/secrets |
| CI and load baseline | Implemented | GitHub Actions gate and `scripts/load_baseline.py` |
| Model accuracy targets, four-week pilot with at least 30 students, surveys, 99% measured uptime | External validation pending | Cannot be claimed without evaluated models, participants, ethics approval, and an observed deployment |

The application is ready for a controlled pre-deployment review. A real institutional pilot still requires institution SSO, malware scanning/object storage, formal Alembic migration governance, privacy/retention and ethics approval, managed secrets/ingress, backup restoration testing, and an institution-owned monitoring destination.

## Current milestone verification

Verified on 20 August 2026:

- 57 automated backend, authorization, ingestion, fallback, nine-module algorithm, live-student-model, consent, packaged configuration, structured-generation, placeholder rejection, risk privacy, originality evidence, and submission privacy tests pass.
- The first-semester dropout candidate exceeds the proposal's F1 target on its untouched public-benchmark test partition (F1 0.8702); institutional validation and subgroup review remain pending.
- Originality evidence matching reaches F1 0.8848 on 150 PAN-PC-11 positives plus 150 unrelated controls. The AI-text classifier reaches 0.982 precision and 0.6297 recall on its untouched PeerRead domain; its result is explicitly non-dispositive.
- Qwen3-4B loads in bfloat16 on the NVIDIA GeForce RTX 5070 Ti, and live GPU smoke requests pass for summarization, quiz generation, and grading.
- The finalized Qwen smoke also passes the Socratic tutor with a grounded non-placeholder answer and retrieval-calibrated confidence. All registered local artifacts pass SHA-256 integrity and representative inference checks; engagement is exported as TorchScript.
- The browser workflow passes for teacher/student sign-in, readable quiz output, modal closing, coursework publishing, lecture upload/access, and mobile navigation.
- The last verified `dist/IALP.exe` passed its packaged smoke test; the release-candidate rebuild must be repeated after any source change.
- Generative modules use grounded deterministic fallbacks when Qwen is unavailable. Path, tutor, and Rasch services have deterministic local degradation; engagement uses consented behavior-only degradation and never fabricates or stores camera evidence.

## Claims that require the deployment/pilot

The code, metrics, A/B assignment, feedback API, and scheduled `scripts/model_monitor.py` trigger are ready, but no software-only test can establish the proposal's four-week learning gain, tutor satisfaction, institutional fairness, 30-student participation, ethics approval, or observed 99% uptime. Those remain explicit acceptance gates rather than completed claims.
