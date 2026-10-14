"""Opt-in Qwen/Gemini reliability test; no key, user DB or chat data is exported.

Uses the three previously authorized CV lectures and a public teaching fixture.
The 100-case manifest is frozen before running. Scores are automated gates, not
independent factual accuracy. --limit permits a pilot without claiming 100 runs.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_services.contracts import QuizRequest
from ai_services.gpu_backend import ModelBackendError, use_backend
from ai_services.model_tasks import generate_quiz
from ai_services.quiz_answer_first import fact_pool
from scripts.diagnose_quiz_generation import MATERIAL
from scripts.benchmark_shared_model import quiz_quality_metrics

OUT=ROOT/"data/evaluations/quiz-answer-first-20261014"
CACHE=ROOT/"deployment/private/uploads/extraction_cache"
FILES=[("CV Lecture 08_cameras_slides.pptx","ef922283620845a7cd48b66a5ebfedeb29427c4ad045617550fdf68026176c5a.json"),
       ("CV Lecture 09_cameras2_slides-2.pptx","ec6a361df6895a2d01764bf3b50100d28cf37072b849a516f75e7fc97ed0d2e8.json"),
       ("CV Lecture 10_homographies_slides.pptx","82a492dc2cb7d99c6ca4849bf704700e4f8406504b2f660dd999b89c5ff08806.json")]


def gemini():
    from cryptography.fernet import Fernet
    from ai_services.gemini_backend import GeminiBackend
    # Read-only, explicitly scoped saved configuration. Never log key/ciphertext.
    with sqlite3.connect((ROOT/"deployment/private/website.db").as_uri()+"?mode=ro",uri=True) as db:
        row=db.execute("SELECT text_model,api_key_encrypted FROM cloud_ai_settings WHERE id=1").fetchone()
    if not row or not row[1]:
        raise RuntimeError("No saved Gemini configuration available for the benchmark")
    key=Fernet((ROOT/"deployment/private/model-settings.key").read_bytes().strip()).decrypt(row[1].encode()).decode()
    return GeminiBackend(row[0],key)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--provider",choices=["qwen","gemini"],required=True)
    parser.add_argument("--limit",type=int,default=100)
    parser.add_argument("--output",type=Path,default=OUT)
    parser.add_argument("--cases",help="Comma-separated frozen case IDs; e.g. 1,2,3,4,5,61,62,63,64,65")
    args=parser.parse_args()
    output=args.output
    output.mkdir(parents=True,exist_ok=True)
    docs=[{"name":name,"text":json.loads((CACHE/file).read_text(encoding="utf-8"))["text"]} for name,file in FILES]
    sets=[docs,[docs[0]],[docs[1]],[docs[2]],[{"name":"ML teaching fixture","text":MATERIAL}]]
    prompts=["Generate 10 MCQs based on the attached lectures", "Create 10 exam practice multiple-choice questions",
             "Make 10 different MCQs covering the lecture concepts", "Create a balanced 10-question revision quiz"]
    levels=[["remember"],["understand"],["apply"],["remember","understand","apply"],["remember","understand"]]
    cases=[]
    for i in range(100):
        request=QuizRequest(topic=prompts[(i//5)%4],question_count=10,question_types=["mcq"],
            bloom_levels=levels[(i//20)%5],documents=sets[i%5])
        cases.append({"id":i+1,"source_set":i%5,"topic":request.topic,"bloom_levels":request.bloom_levels,
                      "eligible_fact_count":len(fact_pool(request))})
    manifest={"cases":cases,"code_sha256":hashlib.sha256((ROOT/"ai_services/quiz_answer_first.py").read_bytes()).hexdigest(),
              "source_hashes":{doc["name"]:hashlib.sha256(doc["text"].encode()).hexdigest() for doc in docs},
              "limitations":["Five source sets with varied prompts/levels, not 100 independent lecture collections.",
                "Prepared native+vision evidence is reused; this measures generation, not fresh image/OCR extraction.",
                "Automatic validation is not independent faculty review."]}
    path=output/"manifest.json"
    if path.exists():
        assert json.loads(path.read_text())==manifest,"The frozen manifest has changed"
    else:
        path.write_text(json.dumps(manifest,indent=2))
    if args.provider=="gemini":
        backend=gemini()
    else:
        from ai_services.ollama_backend import OllamaBackend
        backend=OllamaBackend("qwen3.5:9b")
    print(json.dumps({"provider":backend.model_version,"eligible_facts":[c["eligible_fact_count"] for c in cases[:5]]}),flush=True)
    destination=output/args.provider
    destination.mkdir(exist_ok=True)
    original=backend.generate_json
    calls=[]
    def observed(**kwargs):
        # Save model output on authorized source evidence, never credentials.
        result=original(**kwargs)
        calls.append({"stage":"review" if "correct_options" in kwargs.get("response_schema",{}).get("properties",{}) else "draft",
                      "output":result})
        return result
    backend.generate_json=observed
    selected=set(map(int,args.cases.split(","))) if args.cases else None
    for case in (c for c in cases[:args.limit] if selected is None or c["id"] in selected):
        result_path=destination/f"{case['id']:03}.json"
        if result_path.exists():
            continue
        request=QuizRequest(topic=case["topic"],question_count=10,question_types=["mcq"],
            bloom_levels=case["bloom_levels"],documents=sets[case["source_set"]])
        started=time.perf_counter()
        calls.clear()
        record={"case":case,"model":backend.model_version,"timestamp":datetime.now(timezone.utc).isoformat()}
        try:
            with use_backend(backend):
                result=generate_quiz(request).model_dump()
            record.update(result=result,quality=quiz_quality_metrics(result,10))
        except ModelBackendError as error:
            record["error"]=str(error)
        record.update(seconds=time.perf_counter()-started,calls=calls.copy())
        result_path.write_text(json.dumps(record,indent=2,ensure_ascii=False),encoding="utf-8")
        print(json.dumps({"case":case["id"],"seconds":round(record["seconds"],2),"count":len(record.get("result",{}).get("questions",[])),
                          "error":record.get("error")}),flush=True)
        if any(word in record.get("error","").lower() for word in ("quota","api key","unavailable")):
            break
    records=[json.loads(p.read_text(encoding="utf-8")) for p in destination.glob("[0-9][0-9][0-9].json")]
    summary={"provider":backend.model_version,"requests":len(records),"complete":sum(r.get("quality",{}).get("complete",False) for r in records),
             "counts":[len(r.get("result",{}).get("questions",[])) for r in records],
             "mean_seconds":sum(r["seconds"] for r in records)/max(1,len(records)),
             "faculty_review_completed":False,"target_100_requests_completed":len(records)==100}
    (destination/"summary.json").write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary),flush=True)


if __name__=="__main__":
    main()
