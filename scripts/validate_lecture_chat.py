"""Run the real three-lecture chat request with isolated application data.

This is an opt-in integration diagnostic: it needs the installed Ollama models.
It records model response metadata and output for debugging academic generation.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default="output/lecture-chat-validation.json")
    parser.add_argument("--prompt", default="generate 10 mcq questions")
    parser.add_argument("--vision-model", default="qwen3-vl:8b-instruct", help="Installed Ollama model used only by this isolated validation process")
    parser.add_argument("--vision-cache", type=Path, help="Reuse a specific local test cache instead of the desktop cache")
    parser.add_argument("--extraction-cache", type=Path, help="Reuse an isolated full-document cache for repeated-upload testing")
    parser.add_argument("--exe", type=Path, help="Validate a packaged EXE instead of the source application")
    args = parser.parse_args()
    work = ROOT / "tmp" / f"lecture-chat-{time.time_ns()}"
    work.mkdir(parents=True)
    storage = work / "uploads"
    cache = args.vision_cache or (Path(os.environ.get("LOCALAPPDATA", "")) / "IALP/uploads/vision_cache")
    if cache.exists():
        shutil.copytree(cache, storage / "vision_cache", dirs_exist_ok=True)
    if args.extraction_cache and args.extraction_cache.exists():
        shutil.copytree(args.extraction_cache, storage / "extraction_cache", dirs_exist_ok=True)
    os.environ.update({
        "IALP_DATABASE_URL": f"sqlite:///{(work / 'validation.db').as_posix()}",
        "IALP_STORAGE_DIR": str(storage),
        "IALP_PUBLIC_MODE": "0",
        "IALP_LOCAL_TEXT_MODEL": "qwen3.5:9b",
        "IALP_VISION_MODEL": args.vision_model,
    })
    from fastapi.testclient import TestClient
    import httpx
    from app.main import app
    from ai_services.ollama_backend import OllamaBackend

    report = {"prompt": args.prompt, "vision_model": args.vision_model, "responses": [], "backend_errors": []}
    original_post = httpx.Client.post
    original_generate = OllamaBackend.generate_json

    def observed_post(client, url, *positional, **kwargs):
        response = original_post(client, url, *positional, **kwargs)
        if str(url).endswith("/api/chat"):
            body = kwargs.get("json", {})
            data = response.json()
            report["responses"].append({
                "model": body.get("model"), "options": body.get("options"),
                "prompt_characters": sum(len(item.get("content", "")) for item in body.get("messages", [])),
                "http_status": response.status_code, "response": data,
                "question_plan": (json.loads(match.group(1)) if
                                  (match := re.search(r"exact question plan: (\[.*?\])\.\n", body.get("messages", [{}])[-1].get("content", ""), re.S)) else None),
            })
            print("MODEL", body.get("model"), "status", response.status_code,
                  "done_reason", data.get("done_reason"), "tokens", data.get("eval_count"), flush=True)
        return response

    def observed_generate(backend, **kwargs):
        try:
            return original_generate(backend, **kwargs)
        except Exception:
            report["backend_errors"].append(traceback.format_exc())
            print(report["backend_errors"][-1], flush=True)
            raise

    httpx.Client.post = observed_post
    OllamaBackend.generate_json = observed_generate
    lectures = Path("C:/Users/yousu/Downloads/MSA/CV/Lectures-20260926")
    names = ["CV Lecture 08_cameras_slides.pptx", "CV Lecture 09_cameras2_slides-2.pptx",
             "CV Lecture 10_homographies_slides.pptx"]
    started = time.monotonic()
    process = None
    try:
        if args.exe:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            environment = {**os.environ, "IALP_HEADLESS": "1", "IALP_PORT": str(port)}
            process = subprocess.Popen([str(args.exe.resolve())], env=environment,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            client_context = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=600, trust_env=False)
            deadline = time.monotonic() + 90
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=2, trust_env=False) as probe_client:
                while True:
                    try:
                        probe_client.get("/api/health").raise_for_status()
                        break
                    except httpx.HTTPError:
                        if process.poll() is not None or time.monotonic() >= deadline:
                            raise RuntimeError("Packaged application did not start")
                        time.sleep(0.25)
        else:
            client_context = TestClient(app)
        with client_context as client:
            login = client.post("/api/auth/login", json={"email": "student@ialp.local", "password": "Student123!"})
            client.headers["Authorization"] = f"Bearer {login.json()['token']}"
            report["llm_settings"] = client.get("/api/llm/settings").json()
            course = client.get("/api/courses").json()[0]["id"]
            response = client.post("/api/assistant/messages-with-attachments",
                data={"course_id": str(course), "prompt": args.prompt},
                files=[("files", (name, (lectures / name).read_bytes(),
                       "application/vnd.openxmlformats-officedocument.presentationml.presentation")) for name in names])
            report["status"] = response.status_code
            report["result"] = response.json()
            print("CHAT", response.status_code, json.dumps(report["result"], ensure_ascii=True)[:3000], flush=True)
    except Exception:
        report["exception"] = traceback.format_exc()
        print(report["exception"], flush=True)
    finally:
        if process is not None:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
            process.wait(timeout=10)
        httpx.Client.post = original_post
        OllamaBackend.generate_json = original_generate
        report["elapsed_seconds"] = round(time.monotonic() - started, 2)
        destination = ROOT / args.report
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print("REPORT", destination, flush=True)
    return 0 if report.get("status") == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
