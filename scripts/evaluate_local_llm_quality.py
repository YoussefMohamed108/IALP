"""Public labeled/synthetic diagnostics through the actual local tool functions.

Never changes account settings or sends data to Google. Academic human/pilot
targets are not inferred from these automatic diagnostics.
"""
import argparse
import logging
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_services.gpu_backend import use_backend
from ai_services.ollama_backend import OllamaBackend
from ai_services.contracts import GradingRequest, QuizRequest, SummaryRequest, TutorRequest
from ai_services.model_tasks import grade, generate_quiz, summarize
from scripts.evaluate_phase1_gpu import pearson
from scripts.benchmark_shared_model import quiz_quality_metrics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--grader-cases", type=int, default=200)
    parser.add_argument("--tools-only", action="store_true", help="Preserve completed grader evaluation; rerun only study-tool/vision fixtures")
    args = parser.parse_args()
    output = ROOT / "data/evaluations/local-llm-quality-20261013.json"
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "model":args.model,
              "grader":[], "failures":[], "limitations":["ASAP2 holistic English essays are not MSA assignments or a faculty approval exercise.",
              "Generated-question evidence checks are structural/lexical, not professor approval or independent semantic accuracy."]}
    frame = pd.read_csv(ROOT / "data/datasets/raw/grading/asap2/files/ASAP2_train_sourcetexts.csv",
                        usecols=["essay_id","score","full_text","assignment","prompt_name","source_text_1"])
    # A deterministic frozen public evaluation sample. No fitting/threshold
    # selection uses these labels; protected demographic fields are not loaded.
    cases = frame.sample(n=args.grader_cases, random_state=20261013)
    if args.tools_only:
        report = json.loads(output.read_text())
        report["failures"] = [item for item in report["failures"] if item["module"] == "grader"]
        cases = cases.iloc[:0]
    backend = OllamaBackend(args.model)
    report["validation_events"] = []
    class ValidationObserver(logging.Handler):
        def emit(self, record):
            if record.name == "ialp.ai":
                report["validation_events"].append(record.getMessage())
    observer = ValidationObserver()
    logging.getLogger("ialp.ai").setLevel(logging.INFO)
    logging.getLogger("ialp.ai").addHandler(observer)
    with use_backend(backend):
        for count, row in enumerate(cases.itertuples(index=False), 1):
            request = GradingRequest(submission=str(row.full_text), reference_answer=str(row.assignment), max_score=6,
                rubric=[{"name":"Holistic writing", "points":6, "description":
                    "Evaluate the assigned English essay holistically: argument, evidence, organization, clarity and language. "
                    "1=very weak; 2=weak; 3=adequate; 4=effective; 5=strong; 6=exceptional. "
                    "Do not reward length alone. Feedback at most 15 words; provide one short exact submission quote."}],
                documents=[{"name":str(row.prompt_name), "text":str(row.source_text_1) if pd.notna(row.source_text_1) else ""}])
            started = time.perf_counter()
            try:
                result = grade(request)
                report["grader"].append({"essay_id":row.essay_id,"human_score":float(row.score),
                                          "ai_score":result.score,"seconds":time.perf_counter()-started,
                                          "model_version":result.model_version})
            except Exception as error:
                report["failures"].append({"module":"grader","case":count,"type":type(error).__name__,"message":str(error)[:180]})
            if count % 10 == 0:
                print(f"Grading cases {count}/{len(cases)}; completed={len(report['grader'])}; failures={len(report['failures'])}", flush=True)
                output.write_text(json.dumps(report, indent=2))
        records = report["grader"]
        correlation = pearson([r["ai_score"] for r in records], [r["human_score"] for r in records])
        report["grader_metrics"] = {"evaluated":len(records), "requested":args.grader_cases, "pearson":correlation,
                                   "mae":float(np.mean([abs(r["ai_score"]-r["human_score"]) for r in records])) if records else None,
                                   "meets_200_case_correlation_gate": bool(len(records)>=200 and correlation is not None and correlation>=.8)}
        material = ("[Slide 1] Supervised learning learns a mapping from labeled examples. Classification predicts a discrete class, "
                    "while regression predicts a continuous value.\n[Slide 2] Training data fits model parameters. Validation data selects "
                    "hyperparameters. Test data estimates generalization and must not be used for model selection.\n"
                    "[Slide 3] Precision is true positives divided by predicted positives. Recall is true positives divided by actual positives. "
                    "F1 is the harmonic mean of precision and recall.\n[Slide 4] Overfitting occurs when a model fits training examples but "
                    "generalizes poorly. Regularization and early stopping help limit overfitting.\n[Slide 5] Gradient descent updates model "
                    "parameters using gradients to reduce the loss. Backpropagation computes gradients by the chain rule.")
        documents=[{"name":"quality-fixture.txt","text":material}]
        for name, call in [
            ("quiz",lambda:generate_quiz(QuizRequest(topic="Generate 10 MCQs on these machine learning concepts",documents=documents,question_count=10,question_types=["mcq"]))),
            ("summary",lambda:summarize(SummaryRequest(topic="Summarize the lecture",documents=documents,max_study_cards=3))),
            ("tutor",lambda: __import__("ai_services.tutoring_chatbot",fromlist=["predict"]).predict(
                TutorRequest(question="How is precision different from recall?",mode="explain",documents=documents))),
        ]:
            started=time.perf_counter()
            report.pop(name,None)  # A failed rerun must not leave an older success in the report.
            try:
                result=call().model_dump()
                report[name]={"output":result,"seconds":time.perf_counter()-started}
                if name=="quiz":
                    report[name]["diagnostics"]=quiz_quality_metrics(result,10)
            except Exception as error:
                report["failures"].append({"module":name,"type":type(error).__name__,"message":str(error)[:180]})
            print(f"{name} completed", flush=True)
    # One synthetic legible-text fixture checks the actual vision adapter without
    # uploading a user's private lecture. This is not broad vision accuracy.
    import io
    import re
    from PIL import Image, ImageDraw, ImageFont
    from app.vision_gateway import OllamaVisionProvider
    image = Image.new("RGB", (1100,600), "white")
    drawing = ImageDraw.Draw(image)
    font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 38)
    drawing.multiline_text((40,50), "Camera projection matrix P: 3x4\n\nHomography matrix H: 3x3\n\nAt least 4 point correspondences\n\nRANSAC rejects outliers", font=font, fill="black")
    stream = io.BytesIO()
    image.save(stream,format="PNG")
    try:
        evidence = OllamaVisionProvider(args.model).describe(stream.getvalue(),source_ref="synthetic-quality-fixture",nearby_text="")
        normalized = re.sub(r"\s+", "", evidence.visible_text.casefold()).replace("×","x")
        report["vision"] = {"model":args.model,"visible_text":evidence.visible_text,"description":evidence.description,
                            "dimensions_copied": "3x4" in normalized and "3x3" in normalized,
                            "ransac_copied": "ransac" in normalized,"scope":"One synthetic printed-text fixture only"}
    except Exception as error:
        report["failures"].append({"module":"vision","type":type(error).__name__,"message":str(error)[:180]})
    output.write_text(json.dumps(report, indent=2))
    print(json.dumps({"grader_metrics":report.get("grader_metrics"),"failures":report["failures"],"output":str(output)}),flush=True)


if __name__=="__main__":
    main()
