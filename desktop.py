from __future__ import annotations

from dataclasses import dataclass
import json
import socket
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class GPURuntime:
    project_root: Path
    python: Path
    model_dir: Path


@dataclass(frozen=True)
class LocalSidecar:
    auto_env: str
    endpoint_env: str
    endpoint: str
    module: str
    port: int
    log_name: str
    startup_seconds: int


def discover_dropout_runtime(project_root: Path) -> tuple[Path, Path] | None:
    root = project_root.resolve()
    python = root / ".venv" / "Scripts" / "python.exe"
    model = root / "data" / "models" / "dropout" / "model.ubj"
    metadata = model.with_name("metadata.json")
    service = root / "ai_services" / "dropout_predictor.py"
    return (python, root) if python.is_file() and model.is_file() and metadata.is_file() and service.is_file() else None


def discover_originality_runtime(project_root: Path) -> tuple[Path, Path] | None:
    root = project_root.resolve()
    python = root / ".venv" / "Scripts" / "python.exe"
    model = root / "data" / "models" / "originality" / "ai_text_detector.joblib"
    metadata = model.with_name("ai_text_metadata.json")
    service = root / "ai_services" / "originality_checker.py"
    return (python, root) if python.is_file() and model.is_file() and metadata.is_file() and service.is_file() else None


def discover_service_runtime(project_root: Path, service_file: str, required_file: str | None = None) -> tuple[Path, Path] | None:
    root = project_root.resolve()
    python = root / ".venv" / "Scripts" / "python.exe"
    service = root / "ai_services" / service_file
    requirement = root / required_file if required_file else None
    return (python, root) if python.is_file() and service.is_file() and (requirement is None or requirement.is_file()) else None


def discover_gpu_runtime(project_root: Path) -> GPURuntime | None:
    root = project_root.resolve()
    python = root / ".venv" / "Scripts" / "python.exe"
    model_dir = root / "data" / "models" / "Qwen3-4B"
    server = root / "ai_services" / "phase1_server.py"
    if not python.is_file() or not (model_dir / "config.json").is_file() or not server.is_file():
        return None
    return GPURuntime(project_root=root, python=python, model_dir=model_dir)


def packaged_project_root() -> Path:
    configured = os.getenv("IALP_PROJECT_ROOT")
    if configured:
        return Path(configured)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent.parent
    return Path(__file__).resolve().parent


def configure_gpu_service(runtime: GPURuntime) -> dict[str, str]:
    values = {
        "IALP_AI_BACKEND": "gpu",
        "IALP_AI_DEVICE": "cuda",
        "IALP_AI_REQUIRE_CUDA": "true",
        "IALP_AI_MODEL_ID": str(runtime.model_dir),
        "IALP_MODEL_MODE": "service",
        "QUIZ_SERVICE_URL": "http://127.0.0.1:8010/quiz",
        "GRADING_SERVICE_URL": "http://127.0.0.1:8010/grader",
        "SUMMARY_SERVICE_URL": "http://127.0.0.1:8010/summary",
        "CHATBOT_SERVICE_URL": "http://127.0.0.1:8010/tutor",
    }
    os.environ.update(values)
    _set_model_mode("service")
    return values


def _set_model_mode(mode: str) -> None:
    os.environ["IALP_MODEL_MODE"] = mode
    config_module = sys.modules.get("app.config")
    if config_module is not None and hasattr(config_module, "settings"):
        object.__setattr__(config_module.settings, "model_mode", mode)


def _service_json(url: str, *, method: str = "GET", timeout: float = 3) -> dict:
    request = Request(url, data=(b"" if method == "POST" else None), method=method)
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def start_packaged_gpu_sidecar(*, on_spawn=None) -> subprocess.Popen | None:
    if os.getenv("IALP_LOCAL_TEXT_MODEL", "").strip():
        return None
    auto_default = "1" if getattr(sys, "frozen", False) else "0"
    if os.getenv("IALP_AUTO_GPU", auto_default).lower() not in {"1", "true", "yes"}:
        return None
    if os.getenv("IALP_MODEL_MODE") == "service":
        return None
    runtime = discover_gpu_runtime(packaged_project_root())
    if runtime is None:
        return None
    service_environment = configure_gpu_service(runtime)
    try:
        health = _service_json("http://127.0.0.1:8010/health")
        if health.get("enabled"):
            return None
    except Exception:
        pass

    log_directory = runtime.project_root / "data" / "logs"
    log_directory.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    environment.update(service_environment)
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with (log_directory / "phase1-gpu.out.log").open("a", encoding="utf-8") as output_log, (log_directory / "phase1-gpu.err.log").open("a", encoding="utf-8") as error_log:
        process = subprocess.Popen(
            [str(runtime.python), "-m", "uvicorn", "ai_services.phase1_server:app", "--host", "127.0.0.1", "--port", "8010"],
            cwd=runtime.project_root,
            env=environment,
            stdout=output_log,
            stderr=error_log,
            creationflags=creationflags,
        )
    if on_spawn:
        on_spawn(process)
    try:
        deadline = time.time() + 25
        while time.time() < deadline:
            if process.poll() is not None:
                raise RuntimeError("The local GPU service exited during startup")
            try:
                _service_json("http://127.0.0.1:8010/health")
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("The local GPU service did not become ready")
        # Keep VRAM available for Ollama until Qwen is actually requested.
        if os.getenv("IALP_PRELOAD_LLM", "0").lower() in {"1", "true", "yes"}:
            runtime_status = _service_json("http://127.0.0.1:8010/load", method="POST", timeout=300)
            if not runtime_status.get("loaded") or runtime_status.get("device") == "CPU":
                raise RuntimeError(runtime_status.get("error") or "The model did not load on CUDA")
        return process
    except Exception:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        _set_model_mode("mock")
        for name in ("QUIZ_SERVICE_URL", "GRADING_SERVICE_URL", "SUMMARY_SERVICE_URL", "CHATBOT_SERVICE_URL"):
            os.environ.pop(name, None)
        return None


def _start_local_sidecar(runtime: tuple[Path, Path] | None, sidecar: LocalSidecar, *, on_spawn=None) -> subprocess.Popen | None:
    if os.getenv(sidecar.auto_env, "1").lower() not in {"1", "true", "yes"}:
        return None
    if runtime is None:
        return None
    python, root = runtime
    _set_model_mode("service")
    os.environ[sidecar.endpoint_env] = sidecar.endpoint
    try:
        if _service_json(f"{sidecar.endpoint}/health").get("status") == "healthy":
            return None
    except Exception:
        pass
    log_directory = root / "data" / "logs"
    log_directory.mkdir(parents=True, exist_ok=True)
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with (log_directory / f"{sidecar.log_name}.out.log").open("a", encoding="utf-8") as output_log, (log_directory / f"{sidecar.log_name}.err.log").open("a", encoding="utf-8") as error_log:
        process = subprocess.Popen(
            [str(python), "-m", "uvicorn", sidecar.module, "--host", "127.0.0.1", "--port", str(sidecar.port)],
            cwd=root,
            env=os.environ.copy(),
            stdout=output_log,
            stderr=error_log,
            creationflags=creationflags,
        )
    if on_spawn:
        on_spawn(process)
    deadline = time.time() + sidecar.startup_seconds
    while time.time() < deadline:
        if process.poll() is not None:
            break
        try:
            if _service_json(f"{sidecar.endpoint}/health").get("status") == "healthy":
                return process
        except Exception:
            time.sleep(0.25)
    stop_gpu_sidecar(process)
    os.environ.pop(sidecar.endpoint_env, None)
    return None


def start_dropout_sidecar(*, on_spawn=None) -> subprocess.Popen | None:
    sidecar = LocalSidecar("IALP_AUTO_DROPOUT", "DROPOUT_SERVICE_URL", "http://127.0.0.1:8014", "ai_services.dropout_predictor:app", 8014, "dropout", 20)
    return _start_local_sidecar(discover_dropout_runtime(packaged_project_root()), sidecar, on_spawn=on_spawn)


def start_originality_sidecar(*, on_spawn=None) -> subprocess.Popen | None:
    sidecar = LocalSidecar("IALP_AUTO_ORIGINALITY", "PLAGIARISM_SERVICE_URL", "http://127.0.0.1:8015", "ai_services.originality_checker:app", 8015, "originality", 30)
    return _start_local_sidecar(discover_originality_runtime(packaged_project_root()), sidecar, on_spawn=on_spawn)


def start_remaining_sidecars(*, on_spawn=None, stopped=None) -> list[subprocess.Popen]:
    root = packaged_project_root()
    os.environ.setdefault("IALP_ENGAGEMENT_DEVICE", "cuda")
    definitions = (
        (LocalSidecar("IALP_AUTO_PATH", "PATH_SERVICE_URL", "http://127.0.0.1:8016", "ai_services.path_recommender:app", 8016, "path", 15), "path_recommender.py", None),
        (LocalSidecar("IALP_AUTO_DIFFICULTY", "DIFFICULTY_SERVICE_URL", "http://127.0.0.1:8017", "ai_services.adaptive_difficulty:app", 8017, "difficulty", 15), "adaptive_difficulty.py", None),
        (LocalSidecar("IALP_AUTO_ENGAGEMENT", "ENGAGEMENT_SERVICE_URL", "http://127.0.0.1:8018", "ai_services.engagement_detector:app", 8018, "engagement", 30), "engagement_detector.py", "data/models/engagement/model.pt"),
        (LocalSidecar("IALP_AUTO_KNOWLEDGE", "KNOWLEDGE_SERVICE_URL", "http://127.0.0.1:8019", "ai_services.knowledge_service:app", 8019, "knowledge", 45), "knowledge_service.py", "data/models/originality/all-MiniLM-L6-v2/config.json"),
    )
    processes = []
    for sidecar, service_file, required_file in definitions:
        if stopped is not None and stopped.is_set():
            break
        process = _start_local_sidecar(discover_service_runtime(root, service_file, required_file), sidecar, on_spawn=on_spawn)
        if process is not None:
            processes.append(process)
    return processes


def stop_gpu_sidecar(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        process.kill()


class BackgroundServices:
    """Own children immediately so closing during model warm-up cleans them up."""

    def __init__(self) -> None:
        self.stopped = threading.Event()
        self.lock = threading.Lock()
        self.processes = []

    def track(self, process) -> None:
        with self.lock:
            closing = self.stopped.is_set()
            if not closing:
                self.processes.append(process)
        if closing:
            stop_gpu_sidecar(process)

    def start(self) -> None:
        from app.startup import update_startup

        update_startup(loading=True, stage="Preparing AI tools")
        threading.Thread(target=self.run, daemon=True, name="ialp-model-startup").start()

    def run(self) -> None:
        from app.startup import update_startup

        try:
            for stage, start in (
                ("Loading language model", start_packaged_gpu_sidecar),
                ("Preparing student support", start_dropout_sidecar),
                ("Preparing originality checker", start_originality_sidecar),
            ):
                if self.stopped.is_set():
                    return
                update_startup(loading=True, stage=stage)
                start(on_spawn=self.track)
            if not self.stopped.is_set():
                update_startup(loading=True, stage="Preparing learning tools")
                start_remaining_sidecars(on_spawn=self.track, stopped=self.stopped)
            update_startup(loading=False)
        except Exception:
            update_startup(loading=False, error="Some AI tools could not start. Check the service logs.")

    def close(self) -> None:
        from app.startup import update_startup

        with self.lock:
            self.stopped.set()
            processes = list(reversed(self.processes))
            self.processes.clear()
        for process in processes:
            stop_gpu_sidecar(process)
        update_startup(loading=False)


def serve() -> None:
    import uvicorn

    from app.config import settings
    from app.main import app

    # Windowed PyInstaller applications have no stderr; Uvicorn's default
    # color formatter assumes one exists and otherwise aborts at startup.
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="warning", log_config=None)


def wait_until_ready(timeout: float = 15) -> None:
    from app.config import settings

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((settings.host, settings.port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.15)
    raise RuntimeError("IALP server did not start")


def main() -> None:
    configure_local_models()
    if os.getenv("IALP_HEADLESS") == "1":
        serve()
        return
    services = BackgroundServices()
    services.start()
    try:
        import webview
        from app.config import settings

        threading.Thread(target=serve, daemon=True, name="ialp-api").start()
        wait_until_ready()
        webview.create_window(
            "IALP - Intelligent Adaptive Learning Platform",
            f"http://{settings.host}:{settings.port}",
            width=1440,
            height=920,
            min_size=(1024, 700),
            background_color="#111a2d",
        )
        # Explicit icon also covers source runs, which otherwise show Python's
        # icon. The same asset is embedded in the Windows executable resource.
        webview.start(private_mode=False, icon=str(Path(__file__).resolve().parent / "app" / "static" / "ialp-icon.ico"))
    finally:
        services.close()


def configure_local_models() -> None:
    """Use the installed Ollama text and vision checkpoints in this desktop build."""
    os.environ.setdefault("IALP_PERSONAL_MODE", "1")
    os.environ.setdefault("IALP_DEFAULT_TEXT_MODEL", "qwen3.5:4b")
    os.environ.setdefault("IALP_VISION_MODEL", "qwen3.5:4b")
    os.environ.setdefault("IALP_AUTO_GPU", "0")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback
        from pathlib import Path

        crash_log = os.getenv("IALP_CRASH_LOG")
        if crash_log:
            Path(crash_log).write_text(traceback.format_exc(), encoding="utf-8")
        raise
