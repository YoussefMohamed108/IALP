"""AI half of the hosted website, running on the owner's PC.

The website (Vercel) and its light API store everything in Supabase. This
process connects to the same Supabase database and private storage, runs the
AI routes with a local llama.cpp model (or Ollama / built-in Qwen), and publishes its tunnel
address to the database so the website can find it.

Configuration: deployment/private/pc-backend.env (git-ignored), see
deployment/pc-backend.env.example. Never commit or upload that file.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import sys
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PRIVATE = ROOT / "deployment/private"
REQUIRED = ("IALP_DATABASE_URL", "SUPABASE_URL", "IALP_ALLOWED_ORIGINS")


def read_env_file(path: Path) -> dict[str, str]:
    values = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def validate(environment) -> None:
    missing = [name for name in REQUIRED if not environment.get(name)]
    if missing:
        raise SystemExit("Missing " + ", ".join(missing) + " in deployment/private/pc-backend.env "
                         "(copy deployment/pc-backend.env.example and fill it in).")
    url = environment["IALP_DATABASE_URL"]
    if not url.startswith("postgresql+psycopg://"):
        raise SystemExit("IALP_DATABASE_URL must start with postgresql+psycopg:// (Supabase pooler connection string).")
    if parse_qs(urlsplit(url).query).get("sslmode", [""])[0] not in {"require", "verify-ca", "verify-full"}:
        raise SystemExit("Add ?sslmode=require to IALP_DATABASE_URL.")
    key = environment.get("SUPABASE_SECRET_KEY", "")
    if key and not key.startswith("sb_secret_"):
        raise SystemExit("SUPABASE_SECRET_KEY must be a server-only sb_secret_... key.")
    if not key:
        # Chat and model tools still work; file uploads/downloads report a clear 503.
        print("WARNING: SUPABASE_SECRET_KEY is empty. Lecture files cannot be stored until you add it.", file=sys.stderr)


def settings_key() -> str:
    key_path = PRIVATE / "model-settings.key"
    if not key_path.exists():
        from cryptography.fernet import Fernet
        try:
            descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(Fernet.generate_key())
        except FileExistsError:
            pass
    return key_path.read_text(encoding="ascii").strip()


def owner_credentials() -> dict:
    path = PRIVATE / "owner-login.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    credentials = {"email": "owner@ialp.local", "password": secrets.token_urlsafe(32)}
    with path.open("x", encoding="utf-8") as stream:
        json.dump(credentials, stream, indent=2)
    return credentials


AETHER = Path(r"C:\My Projects\Aether\Source code")
LLAMACPP_DEFAULTS = {
    "IALP_LLAMA_SERVER": str(AETHER / "runtime/vulkan/llama-server.exe"),
    "IALP_GGUF_MODEL": str(AETHER / "models/Qwen3VL-8B-Instruct-Q4_K_M.gguf"),
    "IALP_GGUF_MMPROJ": str(AETHER / "models/mmproj-Qwen3VL-8B-Instruct-F16.gguf"),
}


def text_engine(environment=os.environ) -> str:
    """llamacpp = run one GGUF (Qwen3-VL-8B with vision) through llama.cpp's
    llama-server, like Aether; builtin = load Qwen3-4B weights on the GPU;
    ollama = models installed in Ollama. Default: llamacpp when the GGUF and
    llama-server exist, else builtin when the Qwen3-4B weights exist."""
    choice = environment.get("IALP_TEXT_ENGINE", "").strip().lower()
    if choice in {"llamacpp", "builtin", "ollama"}:
        return choice
    if all(Path(environment.get(key) or default).is_file() for key, default in LLAMACPP_DEFAULTS.items()
           if key != "IALP_GGUF_MMPROJ"):
        return "llamacpp"
    return "builtin" if (ROOT / "data/models/Qwen3-4B/config.json").is_file() else "ollama"


def llamacpp_command(environment=os.environ) -> list[str]:
    """llama-server arguments mirroring Aether's defaults (Vulkan, --fit on, flash attention)."""
    get = lambda key, default="": (environment.get(key) or default).strip()  # noqa: E731
    server, model = get("IALP_LLAMA_SERVER", LLAMACPP_DEFAULTS["IALP_LLAMA_SERVER"]), get("IALP_GGUF_MODEL", LLAMACPP_DEFAULTS["IALP_GGUF_MODEL"])
    for label, path in (("llama-server", server), ("GGUF model", model)):
        if not Path(path).is_file():
            raise SystemExit(f"{label} not found at {path}. Set its path in deployment/private/pc-backend.env.")
    command = [server, "-m", model, "--host", "127.0.0.1", "--port", get("IALP_LLAMACPP_PORT", "8090"),
               "--alias", get("IALP_LLAMACPP_MODEL_NAME", "qwen3-vl-8b"), "--jinja",
               "-c", get("IALP_LLAMACPP_CONTEXT", "32768"), "-np", get("IALP_LLAMACPP_PARALLEL", "1"),
               "-fa", "on", "--fit", "on"]
    device = get("IALP_LLAMACPP_DEVICE", "Vulkan0")
    if device.lower() not in {"", "auto"}:
        command += ["--device", device]
    mmproj = get("IALP_GGUF_MMPROJ", LLAMACPP_DEFAULTS["IALP_GGUF_MMPROJ"])
    if mmproj.lower() not in {"", "off", "none"}:
        if Path(mmproj).is_file():
            command += ["--mmproj", mmproj]
        else:
            print(f"WARNING: mmproj not found at {mmproj}; lecture images will not be read.", file=sys.stderr)
    return command


def start_llamacpp(on_spawn=None, stopped=None, timeout: float = 600):
    """Start llama-server and wait until the model has loaded."""
    import subprocess
    import time
    import httpx
    command = llamacpp_command()
    logs = ROOT / "data/logs"
    logs.mkdir(parents=True, exist_ok=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with (logs / "llama-server.out.log").open("ab") as out, (logs / "llama-server.err.log").open("ab") as err:
        process = subprocess.Popen(command, stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                                   cwd=str(Path(command[0]).parent), creationflags=flags)
    (PRIVATE / "llama-server.pid.json").write_text(json.dumps(process.pid), encoding="utf-8")  # For stop-ai-pc.ps1.
    if on_spawn:
        on_spawn(process)
    url = os.environ["IALP_LLAMACPP_URL"]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not (stopped and stopped.is_set()):
        if process.poll() is not None:
            raise RuntimeError("llama-server exited; see data/logs/llama-server.err.log")
        try:
            if httpx.get(f"{url}/health", timeout=3, trust_env=False).status_code == 200:
                return process
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise RuntimeError("llama-server did not finish loading the model in time")


def start_builtin_qwen(on_spawn=None):
    """Start the shared Qwen3-4B CUDA service (ai_services.phase1_server, port 8010)."""
    import desktop
    if desktop.discover_gpu_runtime(ROOT) is None:
        print("WARNING: Built-in Qwen needs data/models/Qwen3-4B and the CUDA packages in .venv "
              "(requirements-ai-gpu.txt). Falling back to Ollama.", file=sys.stderr)
        return None
    os.environ["IALP_AUTO_GPU"] = "1"
    os.environ.setdefault("IALP_PRELOAD_LLM", "1")  # No Ollama competing for VRAM.
    saved = os.environ.pop("IALP_MODEL_MODE", None)  # The launcher only starts it outside service mode.
    try:
        return desktop.start_packaged_gpu_sidecar(on_spawn=on_spawn)
    finally:
        desktop._set_model_mode(saved or "service")


def configure() -> None:
    PRIVATE.mkdir(parents=True, exist_ok=True)
    file_values = read_env_file(PRIVATE / "pc-backend.env")
    for key, value in file_values.items():
        os.environ.setdefault(key, value)
    validate(os.environ)
    web = PRIVATE / "web-settings.json"
    web_settings = json.loads(web.read_text(encoding="utf-8")) if web.exists() else {}
    credentials = owner_credentials()
    os.environ.setdefault("IALP_SETTINGS_ENCRYPTION_KEY", settings_key())
    os.environ.update({
        "IALP_DEPLOYMENT_ROLE": "ai", "IALP_PUBLIC_MODE": "1",
        "IALP_HOST": "127.0.0.1", "IALP_PORT": os.getenv("IALP_PORT", "8876"),
        "IALP_STORAGE_PROVIDER": "supabase", "IALP_DATABASE_SCHEMA": "ialp",
        "IALP_STORAGE_DIR": str(PRIVATE / "ai-cache"),
        "IALP_TUNNEL_LOG": str(PRIVATE / "tunnel.err.log"),
        "IALP_DEMO_ACCESS": "1" if web_settings.get("demo_access") is True else "0",
        "IALP_BOOTSTRAP_EMAIL": credentials["email"], "IALP_BOOTSTRAP_PASSWORD": credentials["password"],
        "IALP_MODEL_MODE": "service", "IALP_PROJECT_ROOT": str(ROOT),
        "IALP_AUTO_KNOWLEDGE": "0", "KNOWLEDGE_SERVICE_URL": "http://127.0.0.1:8029",
        "IALP_VECTOR_STORE_DIR": str(PRIVATE / "ai-vector_store"),
    })
    os.environ.pop("IALP_REDIS_URL", None)
    engine = text_engine()
    if engine == "llamacpp":
        # One multimodal GGUF serves every text tool and lecture-image reading.
        port = os.getenv("IALP_LLAMACPP_PORT", "8090")
        os.environ["IALP_LLAMACPP_URL"] = f"http://127.0.0.1:{port}"
        os.environ.setdefault("IALP_LLAMACPP_MODEL_NAME", "qwen3-vl-8b")
        os.environ["IALP_LOCAL_TEXT_MODEL"] = os.environ["IALP_LLAMACPP_MODEL_NAME"]
        os.environ.setdefault("IALP_VISION_PROVIDER", "ollama")  # Routed to llama.cpp.
        os.environ.setdefault("IALP_VISION_MODEL", os.environ["IALP_LLAMACPP_MODEL_NAME"])
    elif engine == "ollama":
        os.environ.setdefault("IALP_LOCAL_TEXT_MODEL", os.getenv("IALP_DEFAULT_TEXT_MODEL", "qwen3.5:4b"))
    elif engine == "builtin":
        # Qwen3-4B reads text only; lecture images need Ollama or Gemini vision.
        os.environ.setdefault("IALP_VISION_PROVIDER", "off")


def main():
    configure()
    import desktop
    desktop.configure_local_models()
    from app.seed import initialize_database
    initialize_database()  # Creates/upgrades the shared schema before listening.

    engine = text_engine()

    class AIServices(desktop.BackgroundServices):
        def run(self):
            if engine == "llamacpp" and not self.stopped.is_set():
                from app.startup import update_startup
                update_startup(loading=True, stage="Loading Qwen3-VL-8B with llama.cpp")
                try:
                    start_llamacpp(on_spawn=self.track, stopped=self.stopped)
                except Exception as error:
                    print(f"WARNING: {error}", file=sys.stderr)
            if engine == "builtin" and not self.stopped.is_set():
                from app.startup import update_startup
                update_startup(loading=True, stage="Loading the built-in Qwen model on the GPU")
                try:
                    start_builtin_qwen(on_spawn=self.track)
                except Exception:
                    print("WARNING: Built-in Qwen failed to start; see data/logs/phase1-gpu.err.log.", file=sys.stderr)
            super().run()
            if not self.stopped.is_set():
                sidecar = desktop.LocalSidecar("IALP_AUTO_WEB_KNOWLEDGE", "KNOWLEDGE_SERVICE_URL",
                    "http://127.0.0.1:8029", "ai_services.knowledge_service:app", 8029, "web-knowledge", 45)
                desktop._start_local_sidecar(desktop.discover_service_runtime(ROOT, "knowledge_service.py",
                    "data/models/originality/all-MiniLM-L6-v2/config.json"), sidecar, on_spawn=self.track)

    services = AIServices()
    services.start()
    try:
        desktop.serve()
    finally:
        services.close()


if __name__ == "__main__":
    main()
