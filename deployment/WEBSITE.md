# IALP website — PC-hosted backend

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
