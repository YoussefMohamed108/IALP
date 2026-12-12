"""Publish (PC) and look up (Vercel) the current address of the AI backend.

The PC writes a heartbeat row to the shared database every few seconds. The
website reads it, so a Cloudflare Quick Tunnel address can change on every
restart without rebuilding or redeploying the Vercel site.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import os
from pathlib import Path
import re
import threading

from .database import SessionLocal
from .models import AIBackendStatus
from .startup import startup_status

logger = logging.getLogger("ialp.ai_backend")
HEARTBEAT_SECONDS = 20
STALE_AFTER = timedelta(seconds=75)
_ORIGIN = re.compile(r"https://[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?(:\d{1,5})?")
_QUICK_TUNNEL = re.compile(r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com(?=$|[\s|\"'])", re.I)


def clean_origin(value: str | None) -> str:
    value = (value or "").strip().rstrip("/").lower()
    return value if _ORIGIN.fullmatch(value) else ""


def tunnel_log_origin(path: Path) -> str:
    try:
        matches = _QUICK_TUNNEL.findall(path.read_text(encoding="utf-8", errors="ignore")[-200_000:])
    except OSError:
        return ""
    return clean_origin(matches[-1]) if matches else ""


def current_public_url() -> str:
    """A fixed IALP_AI_PUBLIC_URL wins; otherwise read the Quick Tunnel log."""
    fixed = clean_origin(os.getenv("IALP_AI_PUBLIC_URL"))
    if fixed:
        return fixed
    log = os.getenv("IALP_TUNNEL_LOG")
    return tunnel_log_origin(Path(log)) if log else ""


def publish(public_url: str, *, ready: bool, stage: str = "") -> None:
    with SessionLocal() as db:
        row = db.get(AIBackendStatus, 1) or AIBackendStatus(id=1)
        row.public_url, row.ready, row.stage = public_url, ready, stage[:160]
        row.updated_at = datetime.now(timezone.utc)
        db.add(row)
        db.commit()


def lookup() -> dict:
    """What the website shows: never returns a stale or non-HTTPS address."""
    with SessionLocal() as db:
        row = db.get(AIBackendStatus, 1)
    if not row:
        return {"online": False, "url": "", "ready": False, "stage": "The AI PC has never connected."}
    seen = row.updated_at if row.updated_at.tzinfo else row.updated_at.replace(tzinfo=timezone.utc)
    url = clean_origin(row.public_url)
    online = bool(url) and datetime.now(timezone.utc) - seen < STALE_AFTER
    return {"online": online, "url": url if online else "", "ready": online and row.ready,
            "stage": row.stage if online else "The AI PC is offline. Courses, deadlines and files still work.",
            "last_seen": seen.isoformat()}


class Heartbeat:
    """Background publisher used only on the PC (IALP_DEPLOYMENT_ROLE=ai)."""

    def __init__(self, interval: float = HEARTBEAT_SECONDS):
        self.interval = interval
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self._run, name="ialp-ai-heartbeat", daemon=True)

    def start(self):
        self.thread.start()
        return self

    def beat(self):
        status = startup_status()
        url = current_public_url()
        stage = status.get("error") or status.get("stage") or ("Ready" if url else "Waiting for the tunnel address")
        publish(url, ready=bool(url) and not status.get("loading") and not status.get("error"), stage=stage)

    def _run(self):
        while not self.stopped.is_set():
            try:
                self.beat()
            except Exception:  # A database blip must not stop the PC backend.
                logger.warning("AI backend heartbeat failed; retrying", exc_info=False)
            self.stopped.wait(self.interval)

    def stop(self):
        self.stopped.set()
        try:
            publish("", ready=False, stage="The AI PC was shut down.")
        except Exception:
            pass
