"""Package only public UI files for Vercel; never upload the repository or models."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def build_guide(destination: Path, executable: Path | None = None):
    """Separate allow-listed static guide: no portal, backend proxy or private assets."""
    allowed = {"index.html", "vercel.json", "release-notes.md", "static/project-guide.css", "static/project-guide.js", "downloads/IALP.exe"}
    unexpected = [source for source in destination.rglob("*") if source.is_file()
                  and source.relative_to(destination).as_posix() not in allowed
                  and source.relative_to(destination).parts[0] != ".vercel"]
    if unexpected:
        raise ValueError("The guide output contains unexpected files. Choose a separate deployment directory; no existing files were deleted.")
    destination.mkdir(parents=True, exist_ok=True)
    static = destination / "static"
    static.mkdir(exist_ok=True)
    for name in ("project-guide.css", "project-guide.js"):
        shutil.copy2(ROOT / "app/static" / name, static / name)
    shutil.copy2(ROOT / "app/static/project-guide.html", destination / "index.html")
    notes = ROOT / "docs/DESKTOP_SUPABASE_RELEASE.md"
    if notes.exists():
        shutil.copy2(notes, destination / "release-notes.md")
    if executable:
        (destination / "downloads").mkdir(exist_ok=True)
        shutil.copy2(executable, destination / "downloads/IALP.exe")
    (destination / "vercel.json").write_text(json.dumps({"headers": [{"source": "/(.*)", "headers": [
        {"key": "X-Content-Type-Options", "value": "nosniff"},
        {"key": "X-Frame-Options", "value": "DENY"},
        {"key": "Referrer-Policy", "value": "no-referrer"},
        {"key": "Content-Security-Policy", "value": "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'none'; frame-ancestors 'none'"}]}]}, indent=2), encoding="utf-8")


def build(backend_url: str, destination: Path, *, demo_access: bool = False):
    parsed = urlsplit(backend_url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
        raise ValueError("Use a bare HTTPS backend origin without credentials, paths or query strings")
    destination.mkdir(parents=True, exist_ok=True)
    static = destination / "static"
    static.mkdir(exist_ok=True)
    for source in (ROOT / "app/static").iterdir():
        if source.is_file() and source.suffix in {".css", ".js", ".svg", ".png", ".jpg", ".ico"}:
            shutil.copy2(source, static / source.name)
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    if demo_access:
        html = html.replace('<p id="loginError"', '<p class="form-hint">Testing environment: demo accounts include Admin access. Do not use real student data.</p>\n        <p id="loginError"')
    else:
        html = re.sub(r'<div class="demo-logins">.*?</div>', "", html, flags=re.S)
    html = html.replace('<script src="/static/app.js" defer></script>',
        '<script src="/static/web-runtime.js" defer></script>\n  <script src="/static/app.js" defer></script>')
    (destination / "index.html").write_text(html, encoding="utf-8")
    javascript = (static / "app.js").read_text(encoding="utf-8")
    if not demo_access:
        javascript = re.sub(r"const demo = \{.*?\n\};", "const demo = {};", javascript, count=1, flags=re.S)
    (static / "app.js").write_text(javascript, encoding="utf-8")
    (static / "web-runtime.js").write_text("window.IALP_WEB_QUEUE = true;\n", encoding="utf-8")
    config = {
        "$schema": "https://openapi.vercel.sh/vercel.json",
        "rewrites": [{"source": "/api/:path*", "destination": backend_url.rstrip("/") + "/api/:path*"}],
        "headers": [{"source": "/(.*)", "headers": [
            {"key": "X-Content-Type-Options", "value": "nosniff"},
            {"key": "X-Frame-Options", "value": "DENY"},
            {"key": "Referrer-Policy", "value": "no-referrer"},
            {"key": "Cache-Control", "value": "no-store"},
            {"key": "Permissions-Policy", "value": "camera=(self), microphone=(), geolocation=()"},
            {"key": "Content-Security-Policy", "value": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"},
        ]}],
    }
    (destination / "vercel.json").write_text(json.dumps(config, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--backend-url")
    mode.add_argument("--guide", action="store_true")
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--demo-access", action="store_true", help="Publish the four demo presets for a testing-only website")
    arguments = parser.parse_args()
    arguments.output = arguments.output or ROOT / ("deployment/project-guide" if arguments.guide else "deployment/web-site")
    if arguments.guide:
        build_guide(arguments.output, arguments.executable)
    else:
        build(arguments.backend_url, arguments.output, demo_access=arguments.demo_access)
    print(arguments.output)
