# IALP desktop / shared campus testing release

Updated: 14 October 2026. This is a testing release, not a production-readiness certification.

## Current download build

The 14 October 2026 refactored build separates shared frontend, AI-response and
course-access logic while retaining the forest-green/gold IA mark. Download the
new file again to replace an older copy; Windows may cache an old shortcut icon.

- File: `IALP.exe`, 77,895,244 bytes (about 74.3 MiB), unsigned Windows 64-bit testing build.
- SHA-256: `BC4FADBA2EF31FE1DB6A91EBD245CD686EC1EE240A0586C2F9FB0CA96D04608F`.
- Verification for this build: 374 Python tests and 20 frontend tests passed;
  real-browser controls and isolated packaged startup/static assets checked.
  Measured isolated startup was 4.23 seconds, not an AI response-time benchmark.
  This does not certify a clean-PC GUI installation or specialist model availability.
- No model weights were replaced or included in the EXE. Model-quality targets
  and previously documented experimental limitations are unchanged.
- The final build uses cryptography 50.0.2. The previous `<48` dependency limit
  was removed after the publication audit flagged vulnerable wheels. The patched
  runtime-requirements audit reported no known vulnerabilities in 44 resolved
  packages. A synthetic token encrypted with version 47 decrypted successfully
  with version 50; no real API key or encryption key was rotated or uploaded.
- Fresh collaborator/CPU checkout: 338 tests passed and 11 optional runtime/artifact
  tests explicitly skipped. The full local ML environment still passed all 374.

## Deployment decision

The public Vercel site is the project guide, download page and browser-only hardware calculator. It has no API rewrite to the project owner's computer. The desktop EXE serves its interface on loopback and connects to Ollama on that user's PC. Optional Gemini calls use that local account's key. Supabase Auth and six compact Data API tables provide shared academic records; Supabase runs no inference.

The earlier PC-tunnel portal and all-cloud container design remain in the repository for reference. Do not run the old website/tunnel launcher to redeploy the browser portal over the new guide.

## Start on Windows

1. Download the unsigned `IALP.exe` testing build from [ialpgrad.vercel.app](https://ialpgrad.vercel.app/) or use `dist-refactored/IALP.exe` in this checkout. Windows WebView2 is required by the desktop shell. Review SmartScreen warnings yourself; no security protection should be disabled automatically.
2. Install Ollama from its official Windows download. Use the hardware calculator for a conservative starting point, then run its `ollama pull` command. Models are NOT inside the EXE.
3. Start Ollama and open the EXE. Sign in to a local test account. In **AI model settings**, refresh installed models, select text and vision independently, and save. A model must actually be installed: the `qwen3.5:4b` default is not an automatic download. On this development PC, `qwen3.5:9b` is an installed vision-capable alternative.
4. Alternatively, enter your own Gemini key, refresh available generation models and select text/vision IDs from the dropdowns. Listing a model does not prove your account has generation quota or that it supports every structured-output task. No paid plan is enabled by this release.
5. To mix providers, select Gemini for text and Ollama for vision. Local image descriptions will then become part of text sent to Google. Selecting local vision does not make Gemini text processing private/offline.
6. Open **Shared campus** and connect with a Supabase academic account. Campus credentials and tokens are not saved across restarts. Local demo account privileges do not confer any cloud privileges.

The three cloud test accounts have separate credentials in the development PC's git-ignored `deployment/private/campus-test-accounts.txt`. This file is not distributed or public. These accounts use reserved example.com addresses; they are not university SSO or real-person identities. Use synthetic data only and deactivate/rotate them before launch.

## Account responsibilities

| Role | Shared academic responsibilities |
| --- | --- |
| Administrator | Approve/deactivate users; assign roles and lecturer advising permission; create courses; assign lecturers, enrolments and advisees. |
| Lecturer | Access assigned courses and enrolled students; publish deadlines and approved resource links. Advising is optional and limited to assigned students. |
| Student | Read enrolled course resources and published deadlines; use private local study tools. |

The historical local `teacher` enum means Lecturer. Historical local Advisor accounts are converted to Lecturer plus advising permission when the desktop database initializes; IDs and assignments are preserved. The cloud profiles use only `admin`, `lecturer`, `student`. No self-promotion is permitted through editable Auth metadata or the desktop UI.

## Privacy and database footprint

- Cloud tables: `ialp_profiles`, `ialp_courses`, `ialp_enrolments`, `ialp_advising`, `ialp_activities`, `ialp_resources`.
- Each has RLS and user-JWT authorization; anonymous table reads are revoked. The desktop contains only a publishable key, never a database password or privileged Supabase key.
- Profiles, bounded descriptions, resource links and deadlines are shared. No lecture bytes, extraction caches, full prompts, chat histories, provider keys or model weights enter these tables.
- Queries are paginated to 100 records per table per page. Membership and course indexes support permission checks. The measured entire database footprint after creating this schema was about 13 MB, not just the six tables.
- New AI-chat uploads are temporary. Successful, failed and multi-tool request paths clean up uploaded files after all tools finish. Temporary extraction/vision caches are bypassed; raw document bodies are not duplicated into job inputs. Attachment metadata and generated replies remain local.
- Existing retained files are preserved, not silently deleted. Permanent local lecturer course uploads remain separate. Legacy `IALP_RETAIN_AI_ATTACHMENTS=1` opts back into retention and should not be used in the compact deployment.
- Per-account Gemini keys are encrypted with a per-PC key. This is not protection from the PC owner or end-to-end encryption. Do not copy the local encryption key into a public artifact.
- The free Supabase project can pause after inactivity, and quotas are organization-wide. Check its dashboard before demonstrations. No availability or paid capacity is guaranteed.

## What is verified

- Python regression suite, JavaScript UI tests, packaged headless startup smoke and the public-guide allowlist test.
- Live Supabase sign-in for the three test roles, administrator course/enrolment setup, lecturer deadline creation, student deadline visibility and unauthorized mutation rejection.
- Separate text and vision selection; unsaved-key model discovery; local student key ownership/isolation; successful/failed temporary-upload deletion.
- Readability improvements: system fonts, calmer colors, gentler borders, bounded line length, collapsible image-processing details, scrollable dialogs, keyboard focus and reduced-motion support.

Exact test totals, executable checksum and deployed URL should be recorded in the accompanying completion report. Existing model-quality limitations in `MODEL_RELEASE.md` still apply; no new model was trained by this redesign.

## Important remaining release work

1. **Academic cutover is transitional.** Shared campus works as its own workspace. Existing local test courses, grades and users have not been automatically migrated, and My courses/chat still use the local academic context. A single campus-first login and direct shared-course AI-context integration are not implemented in this release. Do not call the existing local database a cloud cache of all academic records.
2. **Specialist runtime distribution is separate.** The EXE bundles the app shell and external Ollama/Gemini clients, not all trained weights or Python ML sidecars. Local dropout, originality, retrieval and engagement services require the configured project/runtime and artifacts described in `MODEL_RELEASE.md` and the service setup guides. Learning-path/adaptive algorithms can execute in the app; specialist unavailable states must remain explicit. A fresh PC cannot be promised all nine features using only this EXE.
3. Cloud management currently provides create/update and account deactivation. A polished remove-membership/course editing workflow, audit/academic progress synchronization, robust campus-first onboarding and multi-user acceptance testing remain before replacing the full university portal.
4. Publish a signed installer and specialist-runtime package, validate a clean Windows PC, and measure real model latency/quality for the chosen hardware. Current hardware guidance is an estimate, not a benchmark.
5. Before real users: remove testing accounts, establish the real administrator, configure email confirmations, backups, institution-approved resource hosting, monitoring and retention policy; test RLS with unrelated lecturers/students and quota exhaustion.

## Build and maintain

From this checkout, `.\build.ps1 -SkipInstall` runs `pytest tests -q` and packages into `dist-desktop/IALP.exe`. It stops on failed tests or packaging. Omit `-SkipInstall` only when dependencies need installing.

Create the public allowlisted bundle with:

```powershell
.\.venv\Scripts\python.exe scripts/build_web_frontend.py --guide --output deployment/project-guide --executable dist-desktop/IALP.exe
```

Only the guide HTML/CSS/JS, public release notes and explicitly selected EXE are included. No repository-wide upload is permitted. Deployment configuration must have no backend proxy rewrites. Stage and verify a Vercel deployment before promoting it to `ialp-seven.vercel.app`.

Run the opt-in synthetic cloud checks with `python scripts/validate_shared_campus.py --live-test-accounts`. It reads only the named test credential file, uses user JWTs (no service key), prints no passwords/tokens and leaves the named synthetic testing course for manual inspection.

## Official setup references

- [Ollama Windows download](https://ollama.com/download/windows)
- [Ollama GPU support](https://docs.ollama.com/gpu)
- [Qwen 3.5 model family](https://ollama.com/library/qwen3.5)
- [Gemini model-list API](https://ai.google.dev/api/models)
- [Supabase publishable keys and RLS](https://supabase.com/docs/guides/getting-started/api-keys)
- [Supabase plan limits](https://supabase.com/pricing)
