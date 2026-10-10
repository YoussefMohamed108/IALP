"""Opt-in local comparison of the installed text/vision models.

No live database, website configuration, or existing vision cache is modified.
Raw outputs are saved for manual source review; structural validity is not an
accuracy score. Both providers receive identical prepared images and prompts.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
import time
import shutil
import logging

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LECTURES = Path("C:/Users/yousu/Downloads/MSA/CV/Lectures-20260926")
NAMES = ["CV Lecture 08_cameras_slides.pptx", "CV Lecture 09_cameras2_slides-2.pptx",
         "CV Lecture 10_homographies_slides.pptx"]


def quiz_quality_metrics(quiz, requested):
    """Automated diagnostics, explicitly not a human factual accuracy score."""
    from ai_services.model_tasks import _quiz_concept, _quiz_prompt_terms, _repeated_quiz_prompt
    questions = quiz.get("questions", [])
    concepts = [_quiz_concept(item.get("prompt", "")) for item in questions]
    concepts = [item for item in concepts if item]
    prompts, repeated = [], 0
    for item in questions:
        terms = _quiz_prompt_terms(item.get("prompt", ""))
        repeated += int(_repeated_quiz_prompt(terms, prompts))
        prompts.append(terms)
    return {"question_count": len(questions), "complete": len(questions) == requested,
            "structural_errors": sum(len(item.get("options", [])) != 4 or
                len(set(item.get("options", []))) != 4 or item.get("answer") not in item.get("options", []) for item in questions),
            "missing_evidence": sum(not item.get("evidence_excerpt") or not item.get("source_refs") for item in questions),
            "source_coverage": len({source for item in questions for source in item.get("source_refs", [])}),
            "expected_sources": len(quiz.get("sources", [])), "duplicate_concepts": len(concepts) - len(set(concepts)),
            "repeated_prompts": repeated, "independent_semantic_accuracy": None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("images", "pipeline"), default="images")
    parser.add_argument("--vision-model", default="qwen3.5:9b")
    parser.add_argument("--report", type=Path, default=ROOT / "output/shared-model-images.json")
    parser.add_argument("--cache-from", type=Path, help="Copy an earlier isolated trial's uploads cache for a warm-extraction measurement")
    parser.add_argument("--task", choices=("both", "quiz", "summary"), default="both")
    parser.add_argument("--batch-size", type=int, choices=(2, 3), default=2)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    work = ROOT / "tmp" / f"shared-model-{time.time_ns()}"
    work.mkdir(parents=True)
    if args.cache_from:
        for directory in ("vision_cache", "extraction_cache"):
            source = args.cache_from / directory
            if source.exists():
                shutil.copytree(source, work / "uploads" / directory)
    os.environ.update({"IALP_DATABASE_URL": f"sqlite:///{(work / 'validation.db').as_posix()}",
                      "IALP_STORAGE_DIR": str(work / "uploads"), "IALP_PUBLIC_MODE": "0",
                      "IALP_LOCAL_TEXT_MODEL": "qwen3.5:9b", "IALP_VISION_MODEL": args.vision_model,
                      "IALP_QUIZ_BATCH_SIZE": str(args.batch_size)})
    import httpx
    from app.vision_gateway import OllamaVisionProvider, _pptx_images, _prepare_image
    from app.document_ingestion import extract_document_with_vision
    from PIL import Image, ImageDraw
    import io

    report = {"stage": args.stage, "text_model": "qwen3.5:9b", "vision_model": args.vision_model,
              "batch_size": args.batch_size, "validation_events": [],
              "cache_reused_from": str(args.cache_from) if args.cache_from else None,
              "isolated_work_directory": str(work), "calls": [], "results": [],
              "limitations": ["Single local trial, not a standardized accuracy benchmark.",
                              "Question validation is lexical/structural, not independent semantic review.",
                              "Pipeline caps analysis at 24 selected slide/page visual candidates per document, not full visual coverage."]}
    class ValidationEvents(logging.Handler):
        def emit(self, record):
            if record.name == "ialp.ai" and record.levelno >= logging.WARNING:
                report["validation_events"].append(record.getMessage())
    observer = ValidationEvents()
    logging.getLogger("ialp.ai").addHandler(observer)
    original_post = httpx.Client.post
    disable_thinking = True

    def observed_post(client, url, *positional, **kwargs):
        body = kwargs.get("json", {})
        if str(url).endswith("/api/chat") and body.get("model") == "qwen3.5:9b" and disable_thinking:
            body = {**body, "think": False}
            kwargs["json"] = body
        started = time.perf_counter()
        response = original_post(client, url, *positional, **kwargs)
        if str(url).endswith("/api/chat"):
            data = response.json()
            record = {"model": body.get("model"), "vision": any(item.get("images") for item in body.get("messages", [])),
                      "think": body.get("think"), "options": body.get("options"),
                      "elapsed_seconds": round(time.perf_counter() - started, 3),
                      "http_status": response.status_code,
                      "request_fields": list(body.get("format", {}).get("properties", {})) if isinstance(body.get("format"), dict) else [],
                      "requested_counts": {key: {limit: spec.get(limit) for limit in ("minItems", "maxItems")}
                                           for key, spec in body.get("format", {}).get("properties", {}).items() if spec.get("type") == "array"} if isinstance(body.get("format"), dict) else {},
                      **{key: data.get(key) for key in ("done_reason", "load_duration", "prompt_eval_duration",
                                                      "eval_duration", "prompt_eval_count", "eval_count")},
                      "response": data.get("message")}
            report["calls"].append(record)
            print("CALL", record["model"], "vision", record["vision"], "seconds", record["elapsed_seconds"],
                  "stop", record["done_reason"], flush=True)
        return response

    httpx.Client.post = observed_post
    started = time.perf_counter()
    try:
        if args.stage == "images":
            selections = [(0, 9), (0, 31), (1, 4), (1, 18), (2, 7), (2, 100)]
            candidates = [list(_pptx_images(LECTURES / name)) for name in NAMES]
            samples = [(NAMES[file_index], *candidates[file_index][image_index]) for file_index, image_index in selections]
            sheet = Image.new("RGB", (1400, 1500), "white")
            draw = ImageDraw.Draw(sheet)
            for index, (name, ref, blob, nearby) in enumerate(samples):
                prepared = _prepare_image(blob)
                (work / f"sample-{index + 1}.png").write_bytes(prepared)
                picture = Image.open(io.BytesIO(prepared)).convert("RGB")
                picture.thumbnail((650, 420))
                x, y = (index % 2) * 700, (index // 2) * 500
                draw.text((x + 12, y + 8), f"Sample {index + 1}: lecture {name[11:13]}, {ref}", fill="black")
                sheet.paste(picture, (x + 12, y + 45))
            sheet_path = work / "samples.png"
            sheet.save(sheet_path)
            report["sample_sheet"] = str(sheet_path)
            # First probe the unchanged application behavior: Qwen3.5's default
            # thinking may consume the image adapter's small output budget.
            disable_thinking = False
            name, ref, blob, nearby = samples[2]
            try:
                probe = OllamaVisionProvider("qwen3.5:9b").describe(_prepare_image(blob), source_ref=ref, nearby_text=nearby)
                report["unchanged_adapter_probe"] = {"result": asdict(probe)}
            except Exception as error:
                report["unchanged_adapter_probe"] = {"error": f"{type(error).__name__}: {error}"}
            disable_thinking = True
            for model in ("qwen3-vl:8b-instruct", "qwen3.5:9b"):
                provider = OllamaVisionProvider(model)
                ready, detail = provider.ready()
                if not ready:
                    raise RuntimeError(detail)
                for name, ref, blob, nearby in samples:
                    sample_started = time.perf_counter()
                    record = {"model": model, "document": name, "source_ref": ref, "nearby_text": nearby}
                    try:
                        record["output"] = asdict(provider.describe(_prepare_image(blob), source_ref=ref, nearby_text=nearby))
                    except Exception as error:
                        record["error"] = f"{type(error).__name__}: {error}"
                    record["elapsed_seconds"] = round(time.perf_counter() - sample_started, 3)
                    report["results"].append(record)
            with httpx.Client(timeout=10, trust_env=False) as client:
                report["final_residency"] = client.get("http://127.0.0.1:11434/api/ps").json()
        else:
            documents = []
            for name in NAMES:
                document_started = time.perf_counter()
                text, sections, images, visual = extract_document_with_vision(LECTURES / name, ".pptx")
                documents.append({"name": name, "text": text})
                report["results"].append({"document": name, "seconds": round(time.perf_counter() - document_started, 3),
                                           "sections": sections, "image_count": images, "vision": asdict(visual)})
                print("DOCUMENT", name, visual.status, flush=True)
            report["ingestion_seconds"] = round(time.perf_counter() - started, 3)
            from ai_services.contracts import QuizRequest, SummaryRequest
            from ai_services.gpu_backend import use_backend
            from ai_services.ollama_backend import OllamaBackend
            from ai_services.model_tasks import generate_quiz, summarize
            with use_backend(OllamaBackend("qwen3.5:9b")):
                if args.task in ("both", "quiz"):
                    quiz_started = time.perf_counter()
                    quiz = generate_quiz(QuizRequest(topic="course lecture", documents=documents,
                                                     question_count=10, question_types=["mcq"]))
                    report["quiz_seconds"] = round(time.perf_counter() - quiz_started, 3)
                    report["quiz"] = quiz.model_dump(mode="json")
                    report["quality"] = quiz_quality_metrics(report["quiz"], 10)
                    report["quiz_passed"] = len(quiz.questions) == 10 and quiz.model_version == "ollama:qwen3.5:9b"
                    print("QUIZ", len(quiz.questions), quiz.model_version, flush=True)
                if args.task in ("both", "summary"):
                    summary_started = time.perf_counter()
                    summary = summarize(SummaryRequest(topic="Camera geometry and homographies", documents=documents,
                                                        max_key_points=5, max_study_cards=3))
                    report["summary_seconds"] = round(time.perf_counter() - summary_started, 3)
                    report["summary"] = summary.model_dump(mode="json")
                    report["summary_passed"] = summary.model_version == "ollama:qwen3.5:9b"
                    report["summary_complete"] = not summary.partial
                    print("SUMMARY", summary.model_version, flush=True)
    except Exception as error:
        import traceback
        report["error"] = traceback.format_exc()
        print("ERROR", type(error).__name__, str(error), flush=True)
    finally:
        httpx.Client.post = original_post
        logging.getLogger("ialp.ai").removeHandler(observer)
        report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print("REPORT", args.report, flush=True)
    tasks = ("quiz", "summary") if args.task == "both" else (args.task,)
    return 1 if "error" in report or (args.stage == "pipeline" and not all(report.get(f"{task}_passed") for task in tasks)) else 0


if __name__ == "__main__":
    raise SystemExit(main())
