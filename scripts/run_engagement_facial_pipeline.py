"""Coordinate approved saved preprocessing jobs, then the bounded GPU study.

An OS lock prevents duplicate pipelines. Existing downloads/extractions are
waited for rather than restarted. No automatic promotion or new experiments.
"""
import json
import os
import subprocess
import time
import traceback

import psutil

from scripts.engagement_backbone_data import ROOT, save_json, sha256
from scripts.prepare_engagement_facial_sequences import CACHE
from scripts.prepare_openface_research_assets import DATA
from scripts.train_engagement_facial_study import OUTPUT


def running(module, extra=None):
    found = []
    for process in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            arguments = process.info["cmdline"] or []
            if process.pid == os.getpid() or module not in arguments:
                continue
            if extra and extra not in arguments:
                continue
            found.append(process)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return found


def wait_existing(module, extra=None):
    jobs = running(module, extra)
    if jobs:
        print(f"WAIT existing {module} ({len(jobs)} processes); no duplicate launched", flush=True)
    while any(process.is_running() for process in jobs):
        time.sleep(10)


def run(module, *arguments):
    subprocess.run([str(ROOT / ".venv/Scripts/python.exe"), "-u", "-m", module, *arguments], cwd=ROOT,
                   check=True, creationflags=subprocess.CREATE_NO_WINDOW)


def phase(name):
    save_json(OUTPUT / "pipeline-status.json", {"phase": name, "pid": os.getpid(), "updated_unix": time.time()})
    print("PIPELINE " + name, flush=True)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if (OUTPUT / "report.json").exists():
        raise RuntimeError("Completed study must not be rerun")
    import msvcrt
    with (OUTPUT / "pipeline.lock").open("a+b") as lock:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            # Protect pretraining protocol/source across the long preprocessing phase.
            names = ["docs/ENGAGEMENT_FACIAL_SEQUENCE_PROTOCOL_2026-10-14.md", "scripts/train_engagement_facial_study.py",
                "scripts/prepare_engagement_facial_sequences.py", "scripts/engagement_facial_features.py",
                "ai_services/engagement_facial_temporal.py"]
            signature = {name: sha256(ROOT / name) for name in names}
            snapshot = OUTPUT / "preparation-protocol.json"
            if snapshot.exists() and json.loads(snapshot.read_text()) != signature:
                raise ValueError("Preparation protocol changed; preserve outputs and diagnose")
            save_json(snapshot, signature)
            phase("waiting_for_existing_training_extraction")
            wait_existing("scripts.prepare_engagement_facial_sequences", "train")
            if not (CACHE / "train.npz").exists():
                run("scripts.prepare_engagement_facial_sequences", "--split", "train", "--workers", "6")
            phase("validation_extraction")
            wait_existing("scripts.prepare_engagement_facial_sequences", "validation")
            if not (CACHE / "validation.npz").exists():
                run("scripts.prepare_engagement_facial_sequences", "--split", "validation", "--workers", "6")
            phase("public_archive_verification")
            wait_existing("scripts.prepare_openface_research_assets")
            if not (DATA / "secondFeature.zip").exists():
                run("scripts.prepare_openface_research_assets")
            phase("cmose_training_features")
            if not (CACHE / "cmose-train.npz").exists():
                run("scripts.prepare_engagement_facial_sequences", "--split", "cmose")
            if {name: sha256(ROOT / name) for name in names} != signature:
                raise ValueError("Protocol/source changed during preparation")
            phase("gpu_training")
            wait_existing("scripts.train_engagement_facial_study")
            if not (OUTPUT / "report.json").exists():
                run("scripts.train_engagement_facial_study")
            phase("independent_verification")
            run("scripts.verify_engagement_facial_results")
            phase("complete_review_required")
        except BaseException as error:
            save_json(OUTPUT / "pipeline-status.json", {"phase": "failed", "pid": os.getpid(),
                "error": str(error), "updated_unix": time.time()})
            traceback.print_exc()
            raise


if __name__ == "__main__":
    main()
