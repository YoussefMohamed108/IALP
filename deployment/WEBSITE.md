# IALP website: Vercel + Supabase + AI on your PC

## What runs where

```text
Browser ──► Vercel (static site + "light" Python API)  ──► Supabase Postgres + Storage
   │                                                         ▲
   └──── AI requests (HTTPS, Cloudflare tunnel) ──► Your PC ─┘
                                                    (AI backend, llama.cpp model, services)
```

| Piece | Runs on | Handles |
| --- | --- | --- |
| Website UI | Vercel CDN (`public/`, built by `scripts/build_web_frontend.py --split`) | All pages |
| Light API | Vercel Function in Stockholm `arn1`, next to the database (`api/index.py`, `IALP_DEPLOYMENT_ROLE=light`) | Login, people, courses, enrolments, deadlines, dashboards, analytics, audit log, chat history, material lists and downloads |
| Data | Supabase project `IALP` (`ixkrbocebdkdnbijjaxf`) | Private `ialp` schema (accounts, sessions, courses, chats, settings) and private `ialp-files` bucket (lecture files) |
| AI backend | Your PC (`scripts/pc_ai_backend.py`, `IALP_DEPLOYMENT_ROLE=ai`) | Chat/tools (quiz, summary, tutor, grading), model settings, material upload + slide reading, course search, dropout risk |

The website keeps working when your PC is off: people can sign in, see courses,
deadlines, chat history and download materials. AI tools and material uploads
show "AI PC offline" until you start the PC backend.

How the site finds your PC: while running, the PC writes its tunnel address to
the `ai_backend_status` table every 20 seconds. The site reads it through
`/api/ai-backend`. A free Cloudflare Quick Tunnel can therefore change its
address on every restart with no Vercel redeploy and no domain purchase.
Both halves use the same login session (stored in Supabase), and the PC only
accepts browser requests from the website origins you list (CORS).

The AI path list lives in `app/deployment_role.py` and
`app/static/backend-routing.js` (a test checks they match).

## One-time setup

### 1. Supabase (project IALP)

The free project pauses after about a week without use. If it shows "Paused",
press **Restore** in the dashboard before a demo.

1. **Database connection string:** already configured: the website uses a dedicated
   `ialp_app` database login (owner of the `ialp` schema) through the transaction
   pooler `aws-0-eu-north-1.pooler.supabase.com:6543`, set as `IALP_DATABASE_URL`
   in Vercel and in `deployment/private/pc-backend.env`. To rotate it, run
   `ALTER ROLE ialp_app PASSWORD '...'` in the SQL editor and update both places.
   (Using the main `postgres` login instead: Dashboard → **Connect** → **Transaction pooler**
   (port 6543). Copy the URI, change `postgresql://` to `postgresql+psycopg://`,
   put in the database password (URL-encode special characters; reset it under
   Project Settings → Database if you do not know it) and add `?sslmode=require`.)
2. **Secret key:** Project Settings → **API Keys** → **Secret keys** → create one
   (`sb_secret_...`). It is server-only: never put it in browser code or a public file.

The schema is already in place (migration
`deployment/cloud/migrations/20261212_split_website.sql`).

### 2. Vercel (project `ialp`)

1. Project → Settings → **Git**: connect `YoussefMohamed108/IALP`, production
   branch `main`, Root Directory empty (the repository root). `vercel.json` sets
   the build command and output directory. (Alternatively deploy from the repo
   root with `vercel deploy --prod`.)
2. Settings → **Environment Variables** (Production, and Preview if you use previews):
   - `IALP_DATABASE_URL`: the pooler string from step 1.1
   - `SUPABASE_URL`: `https://ixkrbocebdkdnbijjaxf.supabase.co`
   - `SUPABASE_SECRET_KEY`: the `sb_secret_...` key from step 1.2
   - optional `IALP_DEMO_ACCESS=1` to show the four demo-login buttons (testing only)
3. Settings → **Deployment Protection**: if visitors are asked to log in to
   Vercel, turn Vercel Authentication off for production.
4. Redeploy. Note the site address (for example
   `https://ialp-youssefmohamed108s-projects.vercel.app`) for the PC step.

### 3. Your PC

1. `git pull`, then install dependencies once:
   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. Install `cloudflared` (`winget install --id Cloudflare.cloudflared`). Ollama is not
   needed with the default llama.cpp engine (see below).
3. Copy `deployment/pc-backend.env.example` to `deployment/private/pc-backend.env`
   (git-ignored) and fill in the same database URL and secret key, plus
   `IALP_ALLOWED_ORIGINS` = your Vercel site address(es), comma-separated.
4. Optional: `deployment/private/web-settings.json` with `{"demo_access": true}`
   to create the four demo accounts (testing data only).

## Choosing the text model engine on the PC

`IALP_TEXT_ENGINE` in `pc-backend.env`:

- `llamacpp` (default when the files below exist): runs **one** GGUF model with
  llama.cpp's own `llama-server`, the same way Aether does: Aether's Vulkan
  `runtime/vulkan/llama-server.exe`, `Qwen3VL-8B-Instruct-Q4_K_M.gguf` and its
  vision projector `mmproj-Qwen3VL-8B-Instruct-F16.gguf` from
  `C:\My Projects\Aether\Source code`. Flags mirror Aether's: `--fit on` (fills
  free VRAM, the rest goes to the CPU), `--device Vulkan0`, flash attention,
  32k context, on `127.0.0.1:8090`. This single model answers every text tool
  **and** reads lecture images, so neither Ollama nor PyTorch is needed. Paths,
  device, context and port can be changed in `pc-backend.env` (see the example
  file). Logs: `data/logs/llama-server.err.log`. The first start takes a minute
  while the 6 GB of model files load.
- `builtin`: the PC loads the Qwen3-4B weights itself with PyTorch/CUDA
  (`ai_services/phase1_server.py`, port 8010). Text only. Requires
  `requirements-ai-gpu.txt` in `.venv`.
- `ollama`: use models installed in Ollama, including vision models.

## Every time you want AI on the website

1. Only with `IALP_TEXT_ENGINE=ollama`: start Ollama first.
2. Double-click **`Start-IALP-AI-PC.cmd`** in the project folder. It starts the AI
   backend on `127.0.0.1:8876` and a Cloudflare tunnel, then exits.
3. Within about 30 seconds the site shows **AI PC online**.

Stop with `deployment/stop-ai-pc.ps1` (it only stops the processes it started).
Logs: `deployment/private/ai-backend.err.log` and `tunnel.err.log`.

**First run:** on an empty Supabase database the PC creates the administrator
account and saves its credentials to `deployment/private/owner-login.json`.
Sign in to the website with it, then create lecturers, students and courses
under People.

### Fixed tunnel address (optional)

A named Cloudflare Tunnel on a domain you own, or an ngrok static domain, gives
a stable address. Put it in `IALP_AI_PUBLIC_URL` in `pc-backend.env` (for
Cloudflare, also set `IALP_CLOUDFLARE_TUNNEL_TOKEN`; `start-https-tunnel.ps1`
passes it via the environment). If the hostname is not under
`*.trycloudflare.com`, `*.ngrok-free.app` or `*.ngrok.app`, add it to
`connect-src` in the root `vercel.json` Content-Security-Policy.

## Limits

- Vercel Functions accept request bodies up to 4.5 MB, so uploads go straight
  to the PC, and downloads use a 2-minute signed Supabase link issued after
  the course-access check.
- One AI request runs at a time on the PC (process-local queue, as before).
  Interrupted requests are marked failed after a restart; finished chats are kept.
- The PC's GPU/RAM and upload bandwidth limit capacity. A sleeping PC means no AI.
- Free Supabase/Vercel/Cloudflare quotas apply. This is a graduation-project
  demonstration, not an institutional production service.
- Data from the older PC-only `website.db` is not copied automatically.

## Local desktop app

Unchanged: `desktop.py` / `IALP.exe` still runs everything on one origin
(`IALP_DEPLOYMENT_ROLE` defaults to `full`).

---

## Legacy: PC-hosted backend with Vercel rewrite (before December 2026)

Kept for reference. Do not run both setups on port 8876 at once.

Website: https://ialp-seven.vercel.app

## What runs where

Browser → Vercel interface → Cloudflare HTTPS tunnel → PC FastAPI on
`127.0.0.1:8876` → local Ollama and model services.

Only sanitized HTML/CSS/JavaScript files (about 144 KB) are uploaded to Vercel.
Model weights, datasets, database files and private owner passwords stay on your PC.
The intentionally public testing preset passwords are included in the demo-enabled interface.
Requests, credentials and uploaded attachments pass through Vercel and
Cloudflare over HTTPS, so those providers are part of the data-processing path.
Ollama stays on localhost port 11434. No router port forwarding was added.

AI submissions return an authenticated task ID immediately. The website polls
until completion, avoiding the two-minute proxy timeout for inference. One
queued AI request runs at a time, with four admitted requests maximum.
Interrupted requests fail honestly after a restart; completed chats persist.

## Login and data

The website database is separate from the desktop database. Existing desktop
accounts, lecture materials and chats were not automatically published.
The website's course retrieval uses a separate service on localhost port 8029
and a separate index under `deployment/private/vector_store/`.

Administrator credentials: local file `deployment/private/owner-login.json`.
The verification lecturer's credentials, if created, are in
`deployment/private/lecturer-login.json`. Never upload/share these files.
Use People to create lecturer/student/advisor accounts, create courses, assign
lecturers and enrol students. New account emails must pass email validation.
The optional starter course is `CV-VALIDATION` (Computer Vision — Deployment Check).

Testing demo access is currently explicitly enabled in
`deployment/private/web-settings.json` with `"demo_access": true`.
Admin, Teacher, Student and Advisor buttons fill their original preset credentials;
press **Enter workspace** to sign in. All four accounts are active, linked to
`WEB-DEMO`, and the student's advisor assignment is configured. The demo Admin
has full website administrator privileges. Anyone with the site link can use
these credentials: use only test data, not real student records.

To disable testing access before sharing the site, set `"demo_access": false`
in that file, restart the PC backend, rebuild the frontend without `--demo-access`,
and redeploy. Startup then deactivates the four demo accounts and refuses other
active accounts using published preset passwords. New or changed ordinary
website passwords require at least 12 characters.
Private configuration, logs, uploads and `website.db` are gitignored under
`deployment/private/`. Back up the database and uploads together.

## Keep the website backend available

### One-click startup after restarting the PC

Double-click `dist-tools/IALP-Connect-Website.exe` in the original IALP project
folder. No terminal or Codex session is needed. The progress window:

1. Starts the separate website backend, or reuses its verified running process.
2. Starts a temporary Cloudflare tunnel, or reuses the tracked running tunnel.
3. Rebuilds only the sanitized frontend and reconnects Vercel when needed.
4. Shows **Website connected** and provides **Open website** and **Copy tunnel URL**.

Wait for startup to finish before closing the window. Afterwards, closing it
leaves the backend and tunnel running. **Retry / check connection** rechecks
the connection; it does not deliberately restart or stop services. A second
launcher cannot start services concurrently. Unrelated processes are never killed.

Keep the EXE in `ialp/dist-tools/` (or directly in `ialp/`), alongside the
original project. It is a launcher, not a portable copy of the whole application:
the existing `.venv`, backend scripts, Cloudflared, Node.js/npm and authenticated
Vercel CLI are still required. These are currently configured on this PC.
If Vercel login expires, sign in again from the project folder with
`npm.cmd exec --yes --package=vercel -- vercel login`, then press **Retry**.
Startup diagnostics are saved in `deployment/private/launcher.log`.
Do not share the private logs or account files.

The launcher reads the owning team ID from `deployment/web-site/.vercel/project.json`
instead of relying on a hard-coded team name. A `scope-not-accessible` error
can otherwise prevent reconnecting even when the backend and tunnel are healthy.
If sign-in genuinely expires, use the Vercel login command above with the account
that owns the linked project; do not relink to a different project.

The launcher does not start Ollama, alter Windows startup/power settings,
or guarantee continuous availability. Start Ollama separately for AI tools.
After shutdown, start Ollama and double-click the launcher again. Sleeping
the PC also makes the backend unavailable. The temporary tunnel's URL may
change; the launcher automatically updates the existing Vercel website.
This executable explicitly uses temporary tunnels and does not use named-tunnel
tokens that might be present in the environment.

For a terminal-only run or diagnostic check:

```powershell
Start-Process .\dist-tools\IALP-Connect-Website.exe -ArgumentList '--headless' -Wait
# Or run the source with visible progress:
.\.venv\Scripts\python.exe -u scripts/tunnel_launcher.py --headless
```

To rebuild the launcher from source:

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --name IALP-Connect-Website --distpath dist-tools --workpath build/tunnel-launcher --specpath build/tunnel-launcher scripts/tunnel_launcher.py
```

### Manual alternative

Keep the PC awake, internet connected and Ollama running. The backend and
tunnel run as hidden processes; closing Codex does not deliberately stop them.
Do not start duplicate backend instances. No Windows startup task or power
settings were changed. From the project directory:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File deployment/start-pc-backend.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File deployment/start-https-tunnel.ps1
```

Logs and process IDs are under `deployment/private/`. The backend binds only to
loopback, port 8876. The desktop app uses its separate port and database.
Some model services may be shared with the desktop: avoid closing it during
model work until the website backend owns those services.

## Temporary tunnel: important limitation

The Vercel website URL is stable, but the current account-less Cloudflare Quick
Tunnel hostname changes on tunnel restart and has no production uptime guarantee.
After restarting the tunnel, read its new URL from `deployment/private/tunnel.err.log`:

```powershell
.\.venv\Scripts\python.exe scripts/build_web_frontend.py --backend-url https://NEW-HOST.trycloudflare.com --demo-access
$vercelLink = Get-Content deployment/web-site/.vercel/project.json -Raw | ConvertFrom-Json
npm.cmd exec --yes --package=vercel -- vercel deploy --prod --yes --scope $vercelLink.orgId --cwd deployment/web-site
```

For a permanent backend hostname, configure a named Cloudflare Tunnel and a
domain you control, mapping that hostname to `http://localhost:8876`. The
manual `start-https-tunnel.ps1` helper accepts an `IALP_CLOUDFLARE_TUNNEL_TOKEN` environment variable and
passes it through the environment, never command arguments. Rebuild/deploy
the frontend once using that stable HTTPS hostname. This domain setup is not
completed by the temporary deployment. No paid plans or domains were purchased.
The `vercel.app` hostname belongs to Vercel and cannot be configured as your
Cloudflare Tunnel hostname. It can remain the frontend address while a fixed
backend hostname is used behind its API rewrite. A provider-assigned development
domain (for example ngrok's free assigned domain) is another option requiring
that provider's account, quota review and connector configuration; it is not
configured yet. A fixed hostname does not keep an offline or sleeping PC available.

## Verification and limits

```powershell
# Authentication/connectivity only; no new accounts/courses or lecture uploads
.\.venv\Scripts\python.exe scripts/validate_web_deployment.py --url https://ialp-seven.vercel.app --skip-ai --demo-access
# Full AI check (approved by the owner): creates a starter lecturer/course,
# uploads the three CV lectures, checks 10 MCQs, and saves a credential-free report
.\.venv\Scripts\python.exe scripts/validate_web_deployment.py --url https://ialp-seven.vercel.app --demo-access
```

The full report is `output/website-deployment-validation.json`.
The live Vercel-to-PC test returned 10 validated MCQs from the three lectures in
160.81 seconds on 1 October 2026, including upload and uncached visual processing.
Tests cover upload lifetime, result ownership, authentication, restart status and
sanitized packaging. The test suite is isolated before application imports.

This is a graduation-project demonstration deployment, not an institutional
production service. The PC's GPU, RAM and upload bandwidth limit capacity;
desktop and website inference may compete. AI/data access stops when the PC,
backend or tunnel is offline, although the static login page can still load.
Quick Tunnels have concurrency limits and no SSE support; IALP uses polling.
Provider upload, bandwidth and request quotas still apply. Before institutional
use, add a stable tunnel, backups, monitoring, a durable queue, stronger account
policies and a privacy/access review.

Sources: [Vercel proxy limits](https://vercel.com/docs/limits),
[Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).

## Switching local models and Gemini

Sign in with the private owner account and open **AI model settings** (gear).
Choose **Ollama**, refresh the installed models, choose a text/chat model such
as Qwen, and apply. This pauses Gemini server-wide but keeps its encrypted key
and model IDs. Your saved local text selection applies to your account's four
LLM tools; other accounts use their local defaults. Lecture image reading
returns to the backend PC's configured local vision model.

To return to the API, choose **Gemini API** (or **Configure Gemini API**) and
save. Leave the key field blank to reuse the saved key. Gemini text and vision
then apply to all accounts again. Changes affect new requests; already-running
requests can continue using their original configuration. Demo accounts cannot
pause Gemini or replace the owner's key. Installed Ollama models run on the
backend PC, not the website visitor's device. **Built-in Qwen** is the separate
GPU service; choose **Ollama** for a Qwen model installed in Ollama.
