# IALP — Gemini and Supabase cloud migration

Current continuation: [HANDOVER.md](../../HANDOVER.md). The PC-backed website now supports owner switching between Gemini and local models; a later owner-approved Gemini lecture-summary smoke test succeeded with Flash-Lite. The migration-stage status below is dated and does not describe a completed cloud cutover.

## Current status (6 October 2026)

- Separate **IALP** Supabase project created in YoussefMohamed108's Org, eu-north-1, at a confirmed **$0/month**. PrintX was not changed.
- Project reference: `ixkrbocebdkdnbijjaxf`; URL: `https://ixkrbocebdkdnbijjaxf.supabase.co`.
- All 29 app tables created in private `ialp` schema. RLS enabled; `anon` and `authenticated` have no schema access. No browser/Data API access policies by design.
- Private `ialp-files` bucket created with a 25 MiB per-file limit. No public file links or anonymous upload policies.
- Gemini integration implemented for quiz generation, summarization, tutoring and grading, plus lecture-image interpretation. Existing contracts, source-evidence checks and teacher review remain.
- Owner-only key editor implemented in **AI tools → AI model settings (gear) → Gemini API**. Saved keys are encrypted. Blank key input keeps the previous key; saving a replacement affects new requests without restarting. Responses/audit records never return the key.
- Default text and vision model: `gemini-3.5-flash`, verified in current official Google documentation. Model IDs remain editable; availability, quotas and charges depend on your Google project.
- Upload persistence/cache restoration implemented; chats and course access still use the existing Python authorization layer.
- No existing desktop/website accounts, lecture files, chats or trained artifacts have been copied into Supabase.
- **Not live cloud yet**: the Vercel site has not been repointed, and no CPU backend has been deployed. The existing PC tunnel remains the current backend until a verified cutover.
- End-to-end Gemini generation and Supabase file round-trips still require configured backend credentials. Automated provider tests use mocked responses, not real paid calls.
- Verification: **238 Python tests passed**, all four JavaScript UI suites passed, JavaScript syntax and Python compilation passed. Live Supabase SQL verified 29 RLS-enabled tables and the private bucket. After foreign-key indexing, advisors report only expected informational deny-by-default/unused-index notices. Docker image build was not run because the local Docker daemon is stopped; PostgreSQL connection and container startup must be tested once host credentials are configured.

## Architecture

```text
Browser → Vercel /api rewrite → persistent single-worker Python API
                                  ├─ Supabase Postgres: private accounts/courses/chats/settings
                                  ├─ Supabase Storage: private lecture/chat files
                                  ├─ Gemini API: text + document-image interpretation
                                  └─ private CPU services: existing trained non-LLM models
```

Supabase Edge Functions are Deno/V8, not a drop-in host for the Python/PyTorch services. Their memory/CPU/time limits also make long lecture extraction and existing inference jobs unsuitable unchanged. A container-capable CPU backend is still needed to preserve all features. No GPU host or local Qwen/Ollama is needed for Gemini tools.

The independent trained dropout, originality and engagement services are **not replaced by Gemini**. Cloud mode refuses substitute predictions when they are unconnected/unavailable. Learning-path and adaptive-difficulty algorithms remain executable in the API. Optional semantic retrieval remains a separate CPU service; course chunks persist in Postgres and lexical retrieval remains available.

## Required secrets and setup

1. Choose/authorize a persistent CPU backend host. No paid plan has been enabled. Size it for the trained services as well as the headless API; a tiny free web tier is not automatically enough for PyTorch/sentence-transformers.
2. From Supabase **Connect**, obtain the session-pooler connection string. In the backend secret manager, set `IALP_DATABASE_URL` with the `postgresql+psycopg://` driver, URI-encoded database password and `sslmode=require`. The example hostname is deliberately a placeholder, not a guessed endpoint.
3. Obtain/create a server-only `sb_secret_...` key in Supabase **Settings → API Keys**, and set `SUPABASE_SECRET_KEY` on the backend. Do not put it in Vercel public variables, browser code, screenshots or chat. The API uses this key only for private storage.
4. Generate a Fernet encryption key using `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Transfer it privately to the host's `IALP_SETTINGS_ENCRYPTION_KEY` secret. Keep a secure backup; changing it makes saved Gemini keys unreadable. Never commit the generated value.
5. Set the non-secret variables from `.env.example`, and a strong `IALP_BOOTSTRAP_PASSWORD` of at least 20 characters. Initial owner: `owner@ialp.local`. `IALP_AI_SETTINGS_OWNER_EMAIL` may specify a different private administrator; defaults to `IALP_BOOTSTRAP_EMAIL`. Public demo/new administrator accounts cannot manage keys or reset/deactivate the private owner.
6. Either set `GEMINI_API_KEY` as a host secret initially, or sign in as the private owner and save it using AI model settings. The host/environment key is not displayed in the UI. An encrypted saved key takes precedence. The **Test saved key and models** button checks metadata access, not generation quota or answer quality.
7. Build from the repository root: `docker build -f deployment/cloud/Dockerfile -t ialp-cloud .`. Start with secrets injected by the host. The container copies only app/service source and never bundles credentials, user data or trained weights.
8. Deploy the existing trained services separately on private/internal addresses, with only their required model artifacts and CPU runtimes. Configure `DROPOUT_SERVICE_URL`, `PLAGIARISM_SERVICE_URL`, `ENGAGEMENT_SERVICE_URL`, and optionally `KNOWLEDGE_SERVICE_URL`. See the existing service Dockerfiles/requirements; the desktop engagement requirements are CUDA-specific, so do not blindly reuse them on a CPU host. Validate CPU inference before cutover.
9. Verify login, role restrictions, key rotation, a multi-lecture quiz, summaries, grading, tutoring, file re-download after clearing local cache, chat history after restart and each trained service. Then rebuild the frontend with `scripts/build_web_frontend.py --backend-url https://YOUR_BACKEND` and deploy that allowlisted frontend to Vercel.

Use **one API worker and one API instance**. Queue admission, inference serialization, progress/cancellation and rate limiting are currently process-local. Jobs are recorded in Postgres, but queued/running jobs interrupted by a restart are marked failed for resubmission; they are not automatically resumed. Do not deploy this API unchanged as per-request serverless functions or scale to multiple replicas. Durable distributed workers are a separate migration.

The API can use an ephemeral disk cache: committed originals live in Supabase, and downloads/chat attachment reuse restore missing local files with SHA-256 integrity checks. Pending queue files are transient and intentionally not persisted remotely. Failed-upload cleanup is best effort; storage outages can require an orphan-file review. Archiving material retains its original for record preservation.

## Accounts/data migration and rollback

Do not point an existing desktop database at an empty cloud project. The cloud bootstrap creates a separate private owner; other accounts/course content must be migrated deliberately or recreated for testing. Copy only the intended website database/files after explicit selection and take a backup first. Never migrate raw sessions or demo passwords into a public real-user deployment.

The existing PC launchers and local-model preference paths remain available when Gemini is not enabled. No live Vercel rewrite has been changed, so there is no cutover to roll back yet. After a future cutover, retain a known-good frontend/backend deployment until cloud verification passes.

## Security/advisor notes

Supabase security advisors reported only informational **RLS enabled with no policy** notices for private app tables: intentional deny-by-default browser access, with authenticated/authorized server operations over PostgreSQL. No security warning/error was reported at the initial check. The seven uncovered foreign keys were indexed after the performance check. Unused-index information is expected in an empty new database; do not delete indexes before representative workload testing.

Do not add permissive policies to silence the deny-by-default information. If Supabase Auth/browser Data API access is introduced later, design course/user ownership policies first rather than trusting user-editable metadata. The current project continues to use the app's own hashed-password and hashed-session-token authentication.

Gemini receives extracted lecture text, selected slide images, prompts and grading submissions. Use consented testing material and review Google's API data terms/free-tier handling before real student data. Supabase's free tier and Gemini testing quotas are limited and not an always-on production guarantee.

## Official references

- [Gemini 3.5 Flash model capabilities](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash)
- [Gemini structured outputs](https://ai.google.dev/gemini-api/docs/structured-output)
- [Gemini API-key security](https://ai.google.dev/gemini-api/docs/generate-content/api-key)
- [Supabase database connections](https://supabase.com/docs/guides/database/connecting-to-postgres)
- [Supabase API keys](https://supabase.com/docs/guides/getting-started/api-keys)
- [Supabase private downloads](https://supabase.com/docs/guides/storage/serving/downloads)
- [Supabase Edge Function limits](https://supabase.com/docs/guides/functions/limits)
- [RLS no-policy advisor explanation](https://supabase.com/docs/guides/database/database-linter?lint=0008_rls_enabled_no_policy)
