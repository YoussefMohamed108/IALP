# Desktop / project-guide deployment checks

## Outcome

Testing release published at https://ialp-seven.vercel.app/ with the hardware calculator, setup guide, public release notes and Windows download. This is no longer the PC-tunnel login portal. The existing Vercel project/team was reused; no paid plan was activated.

App artifact: `dist-desktop/IALP.exe`, 78,403,275 bytes.
SHA-256: `D2D986E7D48C5F51B6A7911D4D72A11531AF3A75893AE15A47112E7B95A9E32A`.
Public file: https://ialp-seven.vercel.app/downloads/IALP.exe

Vercel deployment: `dpl_4KE8iQUUm1EDMkWvdLrKLwCpCjnE`, production, READY, static frontend, approximately 8.4 seconds from building to ready. Source was the local dirty working tree based on `f5b59fd9f9a524afc73cddf109bec0ba1807551b`; this deployment is not a newly committed Git release.

## Validation

- Full isolated Python suite: **284 passed**, seven known dependency deprecation warnings, 59.64 seconds. Temporary test databases were used, not the real desktop/website databases.
- All six JavaScript `*.test.cjs` suites passed: result rendering, copying, progress/context, Gemini settings, hardware recommendations and study workflow.
- Packaged headless smoke passed: private local chat and memory APIs, per-account student AI settings, shared-campus endpoint and new bundled assets. Measured smoke completion including startup/login/checks: **4.23 seconds**. This is NOT a model generation benchmark or a clean-PC GUI installation test.
- Source UI inspected in the browser: chat/history/side tools and model settings; live campus connection showed the enrolled test student's course and deadline while staff controls were absent.
- Shared campus layout at 375px: no horizontal overflow. Public guide checked at 375px and 812px landscape: no horizontal overflow; actual hardware form returned Qwen3.5 4B for 16GB RAM / 8GB dedicated VRAM.
- Public guide, release notes and EXE HEAD requests all returned HTTP 200. Published executable Content-Length matches the local file.
- Vercel error-log query returned no error/fatal event groups in the recent 30-minute window. This static guide has no model-serving functions. Drains could not be inspected (provider API returned 404); ongoing monitoring remains unverified.
- EXE archive listing found no named private credentials, environment files or encryption-key artifacts. The public guide was built in a separate allowlisted directory, without API rewrites or repository-wide uploads.

## Supabase validation

Only IALP project `ixkrbocebdkdnbijjaxf` was modified; PrintX was untouched. The compact academic migration created six public tables and internal RLS lookup helpers. All six tables have RLS enabled, anonymous SELECT revoked and explicit user policies. Security checks found no warning/error against the new schema. Unused-index informational findings were retained because indexes are needed for the new permission/query patterns; the project has barely any traffic.

Before test-account data, the measured whole database was 13,104,819 bytes. Existing 29-table private legacy schema was empty/locked down and preserved, not deleted. No Supabase Storage or Edge Function inference was introduced.

Three fake test identities were created through the supported Supabase Auth dashboard and assigned active Administrator, Lecturer-with-advising and Student profiles using the trusted database connector. No real person was contacted or impersonated; reserved example.com addresses were used with auto-confirm for these testing-only accounts. Credentials are saved only in the git-ignored `deployment/private/campus-test-accounts.txt`, not this document or any public artifact.

Live user-JWT checks passed:

- Administrator created `TEST-CAMPUS`, assigned the lecturer, enrolled the student and assigned advising.
- Lecturer published a synthetic quiz deadline; enrolled student could read the course and deadline.
- Student could not read the separately created `TEST-NOT-ENROLLED` course.
- Student self-promotion, student course updates, lecturer self-promotion and unauthorized lecturer enrolment were rejected. Student's role remained unchanged.

The synthetic records remain for manual inspection. The repeatable opt-in validator is `scripts/validate_shared_campus.py --live-test-accounts`. It never outputs credentials and uses no privileged API key.

## Legacy-launcher protection

`deployment/site-mode.json` selects guide mode. Both tunnel-launcher binaries in `dist-tools` were rebuilt with an early guide-mode guard, preventing backend/tunnel startup or portal redeployment. Their previous versions were backed up to git-ignored `deployment/private/*-before-guide.exe`. Do not distribute or use the old backups for normal startup. Existing backend/tunnel processes were not killed or otherwise changed by this deployment.

## Remaining work — do not conceal these limitations

This release implements a working **separate shared-campus workspace**, not a complete academic-data cutover. Local course context is still used by My courses and the AI chat. A campus-first unified login, direct cloud-course AI context, existing-record migration and a complete shared academic-progress workflow remain to be implemented and accepted.

The EXE does not include trained specialist-service runtimes/weights. These remain separately configured local services. The new download alone is not a turnkey installer for every feature on a fresh PC. Signed packaging, specialist-runtime distribution, clean-PC validation and representative model-quality/latency benchmarks remain release gates.

See `DESKTOP_SUPABASE_RELEASE.md` for architecture, three-role permissions, privacy, model selection and setup details. Do not use synthetic accounts, default local credentials or experimental advisory predictions with real student data before a production security/consent review.
