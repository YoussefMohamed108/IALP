"""Small standalone launcher; no application or model imports are needed.

The helpers own service startup. This launcher never kills processes, exposes
Ollama, changes power settings, or uploads the project directory to Vercel.
"""
import argparse
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from urllib.request import Request, urlopen
import webbrowser

WEBSITE = "https://ialp-seven.vercel.app"
BACKEND = "http://127.0.0.1:8876"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class LaunchError(RuntimeError):
    """An actionable startup failure that is safe to display."""


def tunnel_origin(log):
    matches = re.findall(
        r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com(?=$|[\s|\"'])",
        log, re.I,
    )
    return matches[-1].lower() if matches else None


def is_backend_process(info, root):
    if not info or str(info.get("Name", "")).lower() not in {"python.exe", "pythonw.exe"}:
        return False
    command = str(info.get("CommandLine", "")).replace("\\", "/").lower()
    script = str(Path(root) / "scripts" / "web_backend.py").replace("\\", "/").lower()
    return bool(re.search(r'(?:^|[\s\"])' + re.escape(script) + r'(?=$|[\s\"])', command))


def is_tunnel_process(info):
    if not info or str(info.get("Name", "")).lower() != "cloudflared.exe":
        return False
    command = str(info.get("CommandLine", ""))
    return bool(re.search(r'\btunnel\b', command) and re.search(
        r'--url\s+"?http://127\.0\.0\.1:8876"?(?=$|\s)', command,
    ))


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def needs_deployment(config, origin, *, website_healthy):
    data = read_json(config, {})
    if not isinstance(data, dict):
        return True
    rewrites = data.get("rewrites", [])
    if not isinstance(rewrites, list):
        return True
    return not website_healthy or not any(
        isinstance(item, dict) and item.get("source") == "/api/:path*"
        and item.get("destination") == origin + "/api/:path*"
        for item in rewrites
    )


def find_project_root(executable):
    location = Path(executable).resolve().parent
    for candidate in (location, location.parent):
        if (candidate / "scripts/web_backend.py").is_file() and (candidate / "deployment/start-https-tunnel.ps1").is_file():
            return candidate
    raise LaunchError("Keep this executable in the IALP project folder or its dist-tools folder.")


def deployment_commands(root, origin):
    root = Path(root)
    require_portal_mode(root)
    link = read_json(root / "deployment/web-site/.vercel/project.json", {})
    if not isinstance(link, dict) or not all(
        isinstance(link.get(field), str) and re.fullmatch(prefix + r"[A-Za-z0-9]+", link[field])
        for field, prefix in (("orgId", "team_"), ("projectId", "prj_"))
    ):
        raise LaunchError("The Vercel project link is missing or incomplete. Link deployment/web-site to the existing IALP project first.")
    settings = read_json(root / "deployment/private/web-settings.json", {})
    build = [str(root / ".venv/Scripts/python.exe"), str(root / "scripts/build_web_frontend.py"),
             "--backend-url", origin, "--output", str(root / "deployment/web-site")]
    if isinstance(settings, dict) and settings.get("demo_access") is True:
        build.append("--demo-access")
    deploy = [shutil.which("npm.cmd") or "npm.cmd", "exec", "--yes", "--package=vercel", "--",
              "vercel", "deploy", "--prod", "--yes", "--scope", link["orgId"],
              "--cwd", str(root / "deployment/web-site")]
    return [build, deploy]


def require_portal_mode(root):
    mode = read_json(Path(root) / "deployment/site-mode.json", {})
    if isinstance(mode, dict) and mode.get("mode") == "guide":
        raise LaunchError("The website is now a project guide; a tunnel is no longer needed. Open IALP.exe for local study tools. This launcher will not overwrite the guide.")


def wait_for(check, *, timeout, detail):
    deadline = time.monotonic() + timeout
    while True:
        result = check()
        if result:
            return result
        if time.monotonic() >= deadline:
            raise LaunchError(detail)
        time.sleep(1)


def powershell(script):
    # Encode scripts instead of relying on nested shell quoting for paths with spaces.
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LaunchError("Windows process inspection failed. Try again after startup settles.") from exc
    if result.returncode:
        raise LaunchError("Windows process inspection failed; no services were stopped.")
    return result.stdout.strip()


def process_info(pid):
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    output = powershell(
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        f"Get-CimInstance Win32_Process -Filter 'ProcessId={pid}' | "
        "Select-Object Name,CommandLine,ProcessId | ConvertTo-Json -Compress"
    )
    try:
        return json.loads(output) if output else None
    except ValueError:
        return None


def backend_listener():
    output = powershell(
        "Get-NetTCPConnection -LocalPort 8876 -State Listen -ErrorAction SilentlyContinue | "
        "Select-Object -ExpandProperty OwningProcess -Unique | ConvertTo-Json -Compress"
    )
    try:
        values = json.loads(output) if output else []
    except ValueError:
        return []
    return values if isinstance(values, list) else [values]


def port_open():
    try:
        with socket.create_connection(("127.0.0.1", 8876), timeout=1):
            return True
    except OSError:
        return False


def health_ok(origin):
    try:
        request = Request(origin + "/api/health", headers={"Cache-Control": "no-cache"})
        with urlopen(request, timeout=5) as response:
            data = json.loads(response.read(1024 * 1024))
        return isinstance(data, dict) and data.get("app") == "IALP" and data.get("database") == "healthy"
    except (OSError, ValueError):
        return False


def run_command(command, root, *, timeout, failure):
    environment = os.environ.copy()
    # This executable explicitly starts a temporary tunnel, not a named tunnel.
    environment.pop("IALP_CLOUDFLARE_TUNNEL_TOKEN", None)
    environment.pop("TUNNEL_TOKEN", None)
    private = Path(root) / "deployment/private"
    private.mkdir(parents=True, exist_ok=True)
    try:
        with (private / "launcher.log").open("a", encoding="utf-8") as log:
            log.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] Running {Path(command[0]).name}\n")
            log.flush()
            result = subprocess.run(command, cwd=root, env=environment, stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=log, timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LaunchError(failure + " See deployment/private/launcher.log.") from exc
    if result.returncode:
        raise LaunchError(failure + " See deployment/private/launcher.log.")


def start_helper(root, name):
    run_command(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", str(Path(root) / "deployment" / name)], root,
                timeout=45, failure=f"Could not run {name}")


@contextmanager
def startup_lock(root):
    """Release the byte-range lock automatically, including after crashes."""
    import msvcrt
    private = Path(root) / "deployment/private"
    private.mkdir(parents=True, exist_ok=True)
    with (private / "launcher.lock").open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise LaunchError("Another launcher is already starting the website. Wait for it to finish.") from exc
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def ensure_backend(root, emit):
    private = root / "deployment/private"
    if port_open():
        listeners = backend_listener()
        if not listeners or not all(is_backend_process(process_info(pid), root) for pid in listeners):
            raise LaunchError("Port 8876 is occupied by another application. No process was stopped.")
        emit("Reusing the running IALP website backend.")
    else:
        recorded = process_info(read_json(private / "backend.pid.json"))
        if is_backend_process(recorded, root):
            emit("The IALP backend is starting; waiting for it.")
        else:
            emit("Starting the PC website backend (models may continue warming up).")
            start_helper(root, "start-pc-backend.ps1")
    wait_for(lambda: health_ok(BACKEND), timeout=90,
             detail="The backend did not become ready. Check deployment/private/backend.err.log.")


def ensure_tunnel(root, emit):
    private = root / "deployment/private"
    info = process_info(read_json(private / "tunnel.pid.json"))
    if info and not is_tunnel_process(info):
        # Windows can recycle a saved PID after shutdown. Do not stop its new
        # owner and do not mistake its existence for our temporary tunnel.
        emit("Ignoring a stale tunnel PID; its unrelated process will be left running.")
        info = None
    if info:
        emit("Reusing the running temporary HTTPS tunnel.")
    else:
        if not shutil.which("cloudflared.exe"):
            raise LaunchError("Cloudflared is missing from PATH. Install it, then retry.")
        emit("Starting a temporary Cloudflare HTTPS tunnel.")
        start_helper(root, "start-https-tunnel.ps1")
    pid = read_json(private / "tunnel.pid.json")

    def current_origin():
        if not is_tunnel_process(process_info(pid)):
            raise LaunchError("The tunnel process stopped. Check deployment/private/tunnel.err.log.")
        try:
            return tunnel_origin((private / "tunnel.err.log").read_text(encoding="utf-8", errors="replace"))
        except OSError:
            return None

    origin = wait_for(current_origin, timeout=45, detail="Cloudflare did not assign a temporary URL. Check tunnel.err.log.")
    emit("Tunnel address: " + origin)
    wait_for(lambda: health_ok(origin), timeout=90,
             detail="The tunnel exists but the public backend is not reachable. Check your internet and tunnel.err.log.")
    return origin


def run_startup(root, emit=print):
    root = Path(root)
    require_portal_mode(root)
    if not (root / ".venv/Scripts/python.exe").is_file():
        raise LaunchError("The project Python environment is missing. Keep the launcher with the original IALP project.")
    with startup_lock(root):
        ensure_backend(root, emit)
        origin = ensure_tunnel(root, emit)
        private = root / "deployment/private"
        saved = read_json(private / "launcher-status.json", {})
        last_origin = saved.get("origin") if isinstance(saved, dict) else None
        public_healthy = health_ok(WEBSITE)
        if last_origin != origin or needs_deployment(root / "deployment/web-site/vercel.json", origin,
                                                   website_healthy=public_healthy):
            if not shutil.which("npm.cmd"):
                raise LaunchError("Node.js/npm is required to reconnect Vercel. The PC backend and tunnel are already running.")
            if not (root / "deployment/web-site/.vercel/project.json").is_file():
                raise LaunchError("The Vercel project link is missing. Link deployment/web-site to the existing IALP project first.")
            emit("Reconnecting Vercel to the temporary address. This can take a minute or two.")
            build, deploy = deployment_commands(root, origin)
            run_command(build, root, timeout=45, failure="Could not prepare the website interface")
            run_command(deploy, root, timeout=300,
                        failure="Vercel reconnect failed. Check your internet and Vercel CLI sign-in")
            wait_for(lambda: health_ok(WEBSITE), timeout=90,
                     detail="Vercel deployment finished but the website API is not yet reachable. Retry shortly.")
        else:
            emit("The website is already connected; no redeployment needed.")
        (private / "launcher-status.json").write_text(json.dumps({
            "website": WEBSITE, "origin": origin, "connected_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }, indent=2), encoding="utf-8")
        emit("Ready: " + WEBSITE)
        emit("You can close this launcher. Keep the PC awake, internet connected and Ollama running.")
        return origin


def show_window(root):
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk
    window = tk.Tk()
    window.title("IALP · Start website")
    window.geometry("720x490")
    window.minsize(600, 400)
    frame = ttk.Frame(window, padding=22)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="IALP website launcher", font=("Segoe UI", 19, "bold")).pack(anchor="w")
    ttk.Label(frame, text="Starts your PC backend and temporary tunnel, then reconnects Vercel.",
              wraplength=650).pack(anchor="w", pady=(8, 16))
    status = tk.StringVar(value="Starting…")
    ttk.Label(frame, textvariable=status, font=("Segoe UI", 11, "bold"), wraplength=650).pack(anchor="w")
    output = scrolledtext.ScrolledText(frame, height=12, wrap="word", font=("Segoe UI", 10), state="disabled")
    output.pack(fill="both", expand=True, pady=12)
    controls = ttk.Frame(frame)
    controls.pack(fill="x")
    events = queue.Queue()
    state = {"busy": False, "origin": None}

    def worker():
        try:
            origin = run_startup(root, lambda text: events.put(("progress", text)))
            events.put(("ready", origin))
        except LaunchError as exc:
            events.put(("error", str(exc)))
        except Exception as exc:
            # Never expose environment variables or credentials in the window.
            events.put(("error", f"Unexpected startup failure ({type(exc).__name__}). Retry or inspect the private service logs."))

    def start():
        if state["busy"]:
            return
        state.update(busy=True, origin=None)
        retry.configure(state="disabled")
        copy.configure(state="disabled")
        status.set("Starting / checking services…")
        threading.Thread(target=worker, daemon=True).start()

    def copy_origin():
        if state["origin"]:
            window.clipboard_clear()
            window.clipboard_append(state["origin"])
            window.update()

    retry = ttk.Button(controls, text="Retry / check connection", command=start)
    retry.pack(side="left")
    ttk.Button(controls, text="Open website", command=lambda: webbrowser.open(WEBSITE)).pack(side="left", padx=10)
    copy = ttk.Button(controls, text="Copy tunnel URL", command=copy_origin, state="disabled")
    copy.pack(side="left")
    ttk.Label(frame, text="Closing this window does not stop the backend or tunnel. Shutting down or sleeping the PC does.",
              wraplength=650).pack(anchor="w", pady=(14, 0))

    def poll():
        try:
            while True:
                kind, text = events.get_nowait()
                if kind == "ready":
                    state.update(busy=False, origin=text)
                    status.set("Website connected — services running")
                    retry.configure(state="normal")
                    copy.configure(state="normal")
                    continue
                output.configure(state="normal")
                output.insert("end", text + "\n")
                output.see("end")
                output.configure(state="disabled")
                if kind == "error":
                    state["busy"] = False
                    status.set("Could not finish — see the message below")
                    retry.configure(state="normal")
        except queue.Empty:
            pass
        window.after(150, poll)

    def close():
        if state["busy"]:
            messagebox.showinfo("Startup in progress", "Please wait until startup finishes or fails before closing.\nThe services will then keep running.")
        else:
            window.destroy()

    window.protocol("WM_DELETE_WINDOW", close)
    window.after(150, poll)
    window.after(200, start)
    window.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", help="Start/check the website without a GUI")
    args = parser.parse_args()
    try:
        location = sys.executable if getattr(sys, "frozen", False) else __file__
        root = find_project_root(location)
        if args.headless:
            run_startup(root)
        else:
            show_window(root)
        return 0
    except LaunchError as exc:
        if args.headless:
            print(str(exc), file=sys.stderr)
        else:
            from tkinter import messagebox
            messagebox.showerror("IALP website launcher", str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
