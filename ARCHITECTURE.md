# IALP architecture and model integration

## Deployment shape

The desktop build is a local shell around the same FastAPI application used by the web deployment. The first release is a modular monolith for simple development, while every AI module already crosses a service boundary through `app/model_gateway.py`. This lets the team move a module to its own container without changing the browser application or role logic.

The current desktop/shared-campus topology and its limitations are described in [DESKTOP_SUPABASE_RELEASE.md](docs/DESKTOP_SUPABASE_RELEASE.md). Sections describing the older PC-backed website and separate advisor role are historical compatibility paths, not a new change to the three-role shared-campus design.

### Source boundaries after the 14 October refactor

- `app/access.py` owns local course read/management guards and role-scoped listing queries. Advising assignments never grant lecturer management of another lecturer's course.
- `app/assistant_routing.py` parses slash commands and chooses tools; API endpoints still check permissions separately before execution. Existing router helper imports remain compatible.
- `ai_services/generation_common.py` owns the common error type, JSON parser and untrusted-document policy without evaluating GPU configuration.
- `ai_services/grounding.py` owns the existing conservative lexical, quantity, mapping and negation guards. These are not semantic-entailment accuracy scores.
- `ai_services/summary_generation.py` owns grounded summaries and bounded field repairs. `model_tasks.summarize()` preserves request-scoped backend selection.
- `app/static/ui-utils.js`, `api-client.js`, `tool-results.js` and `llm-settings.js` separate formatting, requests/job polling, safe result rendering and model settings from `app.js`. Deferred script order is intentional; these are classic scripts sharing the existing portal state, not a new framework or bundler.

The web frontend builder and PyInstaller spec include these static modules through the existing asset-copy rules. The project guide remains a separately allow-listed static site. No database migration or model checkpoint replacement is part of this refactor.

```text
HTML/CSS/JavaScript dashboard
             |
      FastAPI gateway
      /      |       \
 RBAC API  SQL DB   Model gateway
             |       |-- Extracted PDF/PPTX/DOCX context
             |       |-- Quiz generation
             |       |-- Automated grading
             |       |-- Dropout prediction + SHAP
             |       |-- Learning path recommendation
             |       |-- Plagiarism / AI-content review
             |       |-- Socratic RAG tutor
             |       |-- Adaptive difficulty (IRT/Rasch)
             |       |-- Opt-in engagement detection
             |       `-- Slide summarization
             |
  PostgreSQL in production / SQLite in desktop demo
             |
  Extracted course-content chunks + scoped search
```

## Model service contract

Set `IALP_MODEL_MODE=service`, then configure the corresponding `*_SERVICE_URL`. The gateway calls `POST {SERVICE_URL}/predict` with a JSON object and expects a JSON object in response. Each service should also expose:

- `GET /health` for orchestration and readiness checks.
- `GET /metrics` for Prometheus-compatible latency, errors, and resource data.
- `POST /predict` with request validation, request IDs, timeouts, and structured errors.
- A version identifier in responses so jobs remain reproducible.

The API stores model requests, results, latency, requester, course scope, and status in `ai_jobs`. Large binary artifacts and embeddings should be stored externally; the relational database keeps their references and metadata.

## Database ownership and access

- `users`: admins, lecturers, students, and academic advisors in one identity table with a strict role enum. `username` is an optional unique local sign-in identifier; it does not federate with MSA authentication.
- `sessions`: hashed opaque login sessions; raw tokens are never stored.
- `courses`: each course belongs to one teacher.
- `enrollments`: many-to-many membership between courses and students.
- `student_profiles`: live knowledge state, dropout risk, engagement, style, and consent.
- `content_documents`: ingestion state and chunk metadata for PDF/PPTX material.
- `content_chunks`: bounded extracted text linked to its document and course for retrieval.
- `advisor_assignments`: explicit advisor-to-student scope for sensitive intervention data.
- `academic_activities`: course-scoped assignments, quizzes, and projects with deadlines, points, publication, and soft archival.

## Phase 1 local model runtime

`ai_services.phase1_server` mounts the summarizer, quiz generator, and automated grader under one FastAPI process. The three routes share one lazy Qwen3-4B CUDA backend, avoiding duplicate VRAM allocations while preserving the original independent service applications and stable `v1` response contracts. The main gateway still owns authentication, course authorization, attachments, persistence, and degraded fallback; the model process receives bounded extracted text only.

## Originality review runtime

`ai_services.originality_checker` runs independently on port 8015. It combines lexical passage matching, a compact semantic embedding model, and a separately evaluated AI-text stylometry classifier. The gateway adds visible course materials as scoped comparison sources, validates the structured response, stores only a hash/length for pasted submissions, and fails closed if the service is unavailable. The output contains evidence for teacher review and cannot make an academic-integrity decision.
- `ai_jobs`: unified audit and result envelope for all nine AI modules.
- `ai_job_attachments`: immutable file references, hashes, extraction metrics, and owning AI job.
- `audit_logs`: security-relevant account, course, and authentication actions.

Existing desktop databases are upgraded additively on startup for new material-storage metadata. PostgreSQL deployments should use formal Alembic migrations before the pilot.

Production PostgreSQL should add row-level-security policies matching the same rules enforced by the API. Admins have institution scope; teachers have their course and enrolled-student scope; students have self and enrolled-course scope; advisors have read-only scope derived from explicit student assignments.
Only site admins create accounts and units. Lecturers find existing students by exact email for enrolment, avoiding an unrestricted institution-wide student directory. The new UI groups resources and activities under each unit, following MSA's public Moodle guides without asserting private-theme parity.


## Privacy and grading controls

Engagement detection is blocked for a student until explicit consent is recorded. Automated grades are marked for teacher review and remain advisory. Dropout explanations and academic records stay within the assigned teaching/support scope. Training exports must use anonymized identifiers and a defined academic-year retention policy.

## Non-model platform contracts

- Course material: `POST/GET /api/courses/{course_id}/materials`, authenticated download, and teacher/admin archival.
- Enrollment: teacher/admin list, add, and remove operations scoped to course ownership.
- Analytics: `GET /api/analytics/students` returns academic fields in role scope, while numeric dropout risk is disclosed only to the student's assigned advisor.
- Advisor assignment: `POST /api/advisors/assignments` is admin-only and creates the explicit support relationship.
- Course search: `GET /api/knowledge/search` searches extracted lecture chunks after confirming course access.
- Governance: `GET /api/audit-logs` is admin-only and paginated.
- Consent: students can read their profile and independently grant or withdraw engagement consent.
- Document-backed AI run: `POST /api/tools/{slug}/run-with-attachments` accepts course-scoped PDF, PPTX, and DOCX files, extracts their text, and supplies it to the same model gateway contract.
- Coursework: `GET/POST /api/activities` and `DELETE /api/activities/{id}` provide role-scoped deadline publishing and archival without implementing the future quiz or grading models.

Material files use random UUID storage keys, retain the safe original name only for display/download, and store a SHA-256 checksum. This avoids collisions when different users upload files with the same name.
