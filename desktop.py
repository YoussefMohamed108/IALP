from __future__ import annotations

import socket
import os
import threading
import time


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
    if os.getenv("IALP_HEADLESS") == "1":
        serve()
        return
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
    webview.start(private_mode=False)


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
