# IALP source refactoring and recoverable cleanup

Date: 14 October 2026

Publication follow-up: this report records the original refactor checks and its
first EXE hash. Before website promotion, the dependency audit found vulnerable
cryptography wheels; the application was rebuilt with version 50.0.2 and retested.
The current `dist-refactored/IALP.exe` is 77,895,244 bytes, SHA-256
`bc4fadba2ef31fe1db6a91ebd245cd686ec1ee240a0586c2f9fb0ca96d04608f`.
The first 78,458,144-byte EXE below is a historical pre-publication artifact, not
the current download. See `DESKTOP_SUPABASE_RELEASE.md` for current release details.

## Outcome and scope

The application, AI services, frontend, development scripts, tests and deployment source were audited. The changes separate shared logic from large controllers, remove unused imports, consolidate course authorization/listing rules and add repeatable source checks. They preserve the existing tool contracts, per-request provider selection, partial-output safeguards and account permissions.

This is a behavior-preserving refactor, not a new model-training run, database migration, role redesign or production-readiness certification. Existing unrelated working-tree edits were retained. No GitHub push, website deployment or live Gemini generation was performed.

A separate local Windows build is available at `dist-refactored/IALP.exe`. Existing release executables and the website download were not replaced.

## Source changes

### Frontend

Four classic-script modules were extracted from `app/static/app.js`:

| Module | Responsibility |
| --- | --- |
| `ui-utils.js` | Shared escaping, initials, labels and file-size formatting |
| `api-client.js` | Authentication headers, API errors and queued AI-job polling |
| `tool-results.js` | Safe readable output for chat and specialized tools |
| `llm-settings.js` | Independent text/vision selection, discovery and key controls |

`index.html` loads formatting, network and result helpers before `app.js`, and model-settings controls afterward. The existing frontend builder and PyInstaller static-asset rules include them. The separately allow-listed project guide still excludes the portal and private assets.

The API client retains session-change protection, account-specific logout behavior, progress callbacks, cancellation/partial-result handling and offline notifications. The result renderer still escapes generated content rather than inserting arbitrary model HTML.

### AI services

- `generation_common.py` owns the shared error type, JSON parsing/repair and untrusted-document rule. Gemini and Ollama can import it without initializing built-in GPU configuration. Regression tests prove this even when a GPU-only environment value is invalid.
- `grounding.py` owns the existing lexical, numeric, coordinate-direction, negation, readability and repetition checks. These remain conservative heuristics, not semantic-entailment accuracy scores.
- `summary_generation.py` owns the summary workflow and bounded field repairs. `model_tasks.summarize()` passes the request-scoped backend to it, preserving the public entry point and existing tests/callers.
- Translation reads grounding helpers directly, and answer-first quiz generation reads prompt policy directly, rather than importing the entire task implementation for a utility.
- Legacy parser, error and grounding imports remain compatibility aliases to the same implementation; there are no duplicated copies of these algorithms.

No grounding thresholds, retry budgets, model IDs, generation settings or accepted model checkpoints were retuned.

### Backend and development tooling

- `app/access.py` provides one course-management guard and one role-scoped course-ID query. Course, activity and study-dashboard endpoints reuse them. Lecturer management remains restricted to owned courses; advising does not grant management authority.
- `app/assistant_routing.py` separates deterministic slash-command/intent selection from database persistence and API orchestration. Router helper imports remain compatible. Choosing a tool is not permission to execute it; endpoint guards remain in place.
- Unused imports were removed from production, non-locked development/research helpers and tests. No duplicate production source files were found by exact-content hashing; useful historical workflows were not deleted merely because they are not imported at startup.
- `scripts/check_source.py` checks Python syntax without writing compile caches, checks unused imports/duplicate definitions with Ruff, checks every frontend JavaScript file and runs all `*.test.cjs` files. CI and `build.ps1` reuse this entry point.
- `requirements-build.txt` adds development-only `ruff==0.17.0`. Developers need Node.js for the frontend checks; end users do not need it to run the EXE.
- Successful pytest runs dispose the disposable database engine and remove their temporary database/upload root. Failed runs retain their evidence for debugging.

### Size of the separated controllers

These are physical source lines, including blanks; responsibilities were moved, not discarded:

| File | Before | After |
| --- | ---: | ---: |
| `app/static/app.js` | 1,654 | 1,329 |
| `ai_services/model_tasks.py` | 891 | 582 |
| `ai_services/gpu_backend.py` | 254 | 155 |
| `app/routers/assistant.py` | 502 | 455 |

The remaining controller/orchestration code can be split further in future behavior-tested changes. This pass does not claim that every large function or architectural debt has disappeared.

## Removed generated/redundant files

459 files across 226 cleanup targets were removed from the project into a recovery archive: **519,369,493 bytes (495.31 MiB)**.

The targets were:

- Eight verified PyInstaller intermediate-build trees, including old tunnel-launcher build intermediates.
- Python bytecode, pytest and Ruff caches.
- Old `tmp/regression-tests-*` disposable test roots, older than one hour.
- `dist-candidate/IALP.exe`, only after proving its SHA-256 matched the retained `dist/IALP.exe` exactly.

Recovery location:

```text
C:\My Projects\Grad\refactor-backups\20261014-code-cleanup\generated
```

`manifest.json` records each original relative path, size and SHA-256. Every archived file was hash-verified after moving. This removes workspace clutter; the recovery archive still occupies disk space. No irrecoverable bulk deletion was used.

Source/docs backups and the before/after quality audits are alongside that archive in `C:\My Projects\Grad\refactor-backups\20261014-code-cleanup`. The initial inventory contains 274 selected source/document files and the pre-existing Git status. The source backup deliberately excludes private deployment settings, datasets and model data.

To recover a removed generated file, copy its matching relative path from `generated` back into the project. Do not blindly restore the whole source snapshot over later work: compare individual files first, since the pre-existing worktree was already dirty.

For future maintenance:

```powershell
.\scripts\cleanup_generated.ps1         # preview only
.\scripts\cleanup_generated.ps1 -Apply  # move allow-listed targets to a new recovery archive
```

The cleanup tool validates absolute paths, rejects links/reparse-point ancestors, refuses to overwrite archives and refuses cleanup while Python/IALP processes are running. It does not traverse `data`, `.venv`, `.git`, `output` or private deployment configuration.

## Protected work

The following were intentionally retained:

- All active trained model artifacts, datasets, feature caches and study results/protocols.
- The original proposal, literature reviews, source papers and genuine survey material.
- Live application databases, course material, account preferences, API keys and private deployment files.
- Current release/review EXEs and historical compatibility entry points.
- All 15 unique source files locked by completed engagement-study SHA-256 protocols. Three unused-import findings in those locked scripts are explicitly exempted in `ruff.toml` (formerly `pyproject.toml`) rather than changing experiment evidence.

The active engagement artifacts still have their original hashes:

| Artifact | SHA-256 |
| --- | --- |
| `model.pt` | `8c4d3a91ee56b5908aa6355d736b80ceaeadbd8942d87b929c860ad5c561565f` |
| `model.ts` | `5b166a33f0596e51b14d10729bd3a483a6f46cd4c56941f9a55c48e9424b46df` |
| `metadata.json` | `14e73aad1df7985dc0cab5dfbe3584825ced33cbdac15c315af61a0dca3fb8af` |

## Verification

- Before refactoring: **361 Python tests passed**, 7 dependency deprecation warnings.
- New regression boundaries were checked failing before implementation, then passing afterward.
- Final full suite: **374 Python tests passed**, 7 pre-existing dependency deprecation warnings, in 64.48 seconds.
- Final source gate: **194 Python files** parsed successfully; Ruff unused-import/duplicate-definition checks passed with the documented study-file exemptions.
- **9 frontend JavaScript files** passed syntax checks and **20 Node test cases across 8 test files** passed.
- A real Edge/Playwright smoke used an isolated database and mocked model-discovery responses. Login, course listing, chat controls, Gemini/local settings visibility, modal closure and result rendering passed with no JavaScript or missing-static-asset errors. Desktop/mobile screenshots are in `output/refactor-20261014`.
- PyInstaller built the new EXE successfully. A clean-process packaged smoke verified static modules, login, private chat/memory, personal model settings, campus status and the project guide. Measured isolated startup was **4.28 seconds**; this is one smoke run, not a performance benchmark or model response-time promise.
- Archive hashes, active engagement hashes and protected study-source hashes were checked again after cleanup. `git diff --check` passed.

New EXE:

```text
Path:   dist-refactored/IALP.exe
Bytes:  78,458,144
SHA256: 4b8d711a2353a9dd46f913ac51f261b719f5e0561bbf925ac550a0cfeac5be06
```

Checks did not retrain models, claim improved engagement accuracy, send live lecture data to Gemini, exercise a real Supabase account, or change the public website. Specialist model runtimes/weights remain external to the EXE as before.
