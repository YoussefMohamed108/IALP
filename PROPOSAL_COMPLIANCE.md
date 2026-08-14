# Proposal implementation matrix

This matrix distinguishes implemented application infrastructure from the nine AI modules and from research/pilot outcomes that require real users, trained models, or deployed infrastructure.

| Proposal area | Status | Evidence |
|---|---|---|
| Admin, teacher, student, advisor RBAC | Implemented | Server-side role checks, course/enrollment scope, advisor assignments, automated authorization tests |
| Accounts, courses, enrollments | Implemented | CRUD APIs, audit events, university-style portal |
| Lecture material library | Implemented | PDF/PPTX/DOCX/TXT upload, checksum, authenticated download, archival |
| Course knowledge ingestion | Implemented | Immediate extraction, bounded chunks in `content_chunks`, course-scoped lexical search; embedding hook remains a model/RAG concern |
| Assignments, quizzes, projects, deadlines | Implemented | Published/draft coursework and teacher archival; AI-generated quiz/grading logic is deferred |
| Nine model integration boundaries | Implemented | Stable tool catalog, role scopes, attachment context, service URLs, persistence, timeout/fallback |
| Nine model algorithms/training | Intentionally deferred | Deterministic integration placeholders only |
| Risk privacy | Implemented | Only assigned advisors receive numeric dropout risk; admin/teacher/student payloads are redacted |
| Engagement consent | Implemented | Student opt-in/out gate; no camera feature is implemented |
| Security and auditability | Implemented for local/staging | Hashed sessions, expiry, upload limits, CSP/security headers, rate limits, audit log, request IDs |
| Observability and resilience | Implemented | Database health, nine service states, Prometheus metrics, JSON logs, safe model-service fallback |
| Windows application | Implemented | PyInstaller build and persistent local data directory |
| Container/shared database profile | Implemented as deployment scaffold | Docker API, PostgreSQL and Redis services; production secret/object-store/ingress configuration is environment owned |
| CI and load baseline | Implemented | GitHub Actions gate and `scripts/load_baseline.py` |
| Model accuracy targets, 100-user pilot, SUS survey, 99% measured uptime | External validation pending | Cannot be claimed without trained models, participants, ethics approval, and an observed deployment |

The application is ready for model integration and controlled demonstrations. A real institutional pilot still requires SSO, malware scanning/object storage, formal database migrations, institutional privacy/retention approval, and infrastructure-specific backup/monitoring configuration.
