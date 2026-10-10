"""Exercise the packaged app against a deterministic Ollama-compatible server.

This checks integration and packaging, not the quality of a real downloaded LLM.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import fitz
import httpx

ROOT = Path(__file__).resolve().parents[1]
requests = []
answer = {
    "summary": "Backpropagation calculates gradients for neural networks.",
    "key_points": ["It calculates gradients."],
    "study_cards": [{"front": "What does backpropagation calculate?", "back": "Gradients", "source_ref": "lecture.pdf"}],
    "sources": ["lecture.pdf"], "grounded": True,
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"models": [{"name": "custom:latest"}]}).encode())

    def do_POST(self):
        requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"message": {"content": json.dumps(answer)}}).encode())


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="ialp-ollama-smoke-") as temporary:
        folder = Path(temporary)
        env = {**os.environ, "IALP_HEADLESS": "1", "IALP_PORT": str(port),
               "IALP_DATABASE_URL": f"sqlite:///{(folder / 'test.db').as_posix()}",
               "IALP_STORAGE_DIR": str(folder / "uploads"),
               "IALP_CRASH_LOG": str(folder / "crash.log"),
               "IALP_OLLAMA_URL": f"http://127.0.0.1:{server.server_port}"}
        process = subprocess.Popen([str(ROOT / "dist" / "IALP.exe")], env=env,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=20, trust_env=False) as client:
                deadline = time.monotonic() + 90
                while True:
                    try:
                        client.get("/api/health").raise_for_status()
                        break
                    except httpx.HTTPError:
                        if time.monotonic() > deadline or process.poll() is not None:
                            raise RuntimeError("Packaged app did not start")
                        time.sleep(0.25)
                assert client.get("/api/llm/settings").status_code == 401
                token = client.post("/api/auth/login", json={"email": "teacher@ialp.local", "password": "Teacher123!"}).json()["token"]
                client.headers["Authorization"] = f"Bearer {token}"
                selection = {"provider": "ollama", "model": "custom:latest"}
                response = client.put("/api/llm/settings", json=selection)
                response.raise_for_status()
                assert response.json() == selection
                course_id = client.get("/api/courses").json()[0]["id"]
                with fitz.open() as document:
                    page = document.new_page()
                    page.insert_text((72, 72), "Backpropagation calculates gradients for neural networks.")
                    pdf = document.tobytes()
                response = client.post("/api/tools/slide-summarizer/run-with-attachments",
                    data={"course_id": str(course_id), "input": json.dumps({"topic": "Backpropagation", "max_study_cards": 1})},
                    files={"files": ("lecture.pdf", pdf, "application/pdf")})
                response.raise_for_status()
                assert response.json()["source"] == "ollama"
                assert response.json()["result"]["model_version"] == "ollama:custom:latest"
                assert requests[0]["model"] == "custom:latest"
                assert "Backpropagation calculates gradients" in requests[0]["messages"][1]["content"]
                node = Path(os.environ.get("IALP_SMOKE_NODE", "C:/Users/yousu/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe"))
                subprocess.run([str(node), str(ROOT / "tests/llm_settings_visual_smoke.cjs")],
                               env={**env, "IALP_SMOKE_URL": f"http://127.0.0.1:{port}"}, check=True, timeout=90)
                answer.clear()
                response = client.post("/api/tools/slide-summarizer/run", json={"course_id": course_id, "input": {
                    "topic": "AI", "documents": [{"name": "lecture.pdf", "text": "Neural networks learn from examples."}]}})
                assert response.status_code == 502, response.text
                print("Packaged Ollama settings, PDF generation, UI persistence, and invalid-output checks passed")
        finally:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
            process.wait(timeout=10)
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
