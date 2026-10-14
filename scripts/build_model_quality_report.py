"""Consolidate measured results without treating smoke tests as target accuracy."""
from datetime import datetime, timezone
import json
import math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def read(relative):
    return json.loads((ROOT/relative).read_text(encoding="utf8"))


def main():
    classifiers=read("data/evaluations/classifier-audit-20261013.json")
    retrieval=read("data/evaluations/retrieval-quality-20261013.json")
    llm=read("data/evaluations/local-llm-quality-20261013.json")
    essay=read("data/models/grading/asap2-candidate-20261013/metadata.json")
    pan=read("data/evaluations/pan-quality-20261013.json")
    current_engagement=read("data/models/engagement/metadata.json")
    behavioral=read("data/models/dropout/behavioral-quality-candidate-20261013/metadata.json")
    originality=read("data/models/originality/multigenerator-candidate-20261013/report.json")
    experiments={name:read(f"data/models/engagement/{name}/report.json") for name in
                 ["quality-candidate-20261013","refined-candidate-20261013","tcn-candidate-20261013"]}
    r=essay["test_metrics"]["pearson"]
    z=math.atanh(r)
    delta=1.959963984540054/math.sqrt(essay["test_metrics"]["samples"]-3)
    essay["pearson_ci95"]=[math.tanh(z-delta),math.tanh(z+delta)]
    modules=[
        {"module":"quiz-generator","target":"80% professor approval on 100 blind-reviewed questions",
         "status":"human_review_pending","diagnostics":llm.get("quiz",{}).get("diagnostics"),
         "changes":["Distinct fact selection within slides without redundant self-contained aggregates","Shared teaching predicate validation","Batch-specific schema enums and source-ID ordering","Single-question local provider batches","Contradiction checks"],
         "approval_rate":None},
        {"module":"automated-grader","target":"Pearson >=0.80 on 200 human-scored submissions",
         "status":"general_llm_gate_failed; bounded_essay_candidate_passed",
         "current_local_llm":llm["grader_metrics"],"new_essay_candidate":essay,
         "changes":["Refuse positive marks with fabricated/blank evidence","Trained separate public-essay scorer"],
         "candidate_promoted":False,"scope":"New scorer is not validated for arbitrary university rubrics or unseen prompts"},
        {"module":"dropout-predictor","target":"F1 >=0.75 on behavioral data",
         "status":"UCI_academic_benchmark_passes; day60_behavioral_gate_fails",
         "applied_model":classifiers["dropout"],"behavioral_candidate":behavioral["test_metrics"],
         "changes":["Exact unique active-day/resource counts across CSV chunks","GPU behavioral retraining in separate candidate"],
         "candidate_promoted":False},
        {"module":"path-recommender","target":"10% quiz-score uplift after four-week controlled pilot",
         "status":"pilot_pending","uplift":None,"changes":["No invented similar-peer statistics when no peer evidence exists"]},
        {"module":"plagiarism-detector","target":"Labeled plagiarism F1 and AI-writing accuracy; no numeric proposal threshold specified",
         "status":"PAN_benchmark_passes_operational_gate; AI_generator_drift_detected",
         "matching":pan,"applied_detector":classifiers["originality"],"new_multigenerator_candidate":originality,
         "candidate_promoted":False,"reason":"Validation regressed and BLOOM false positives increased; do not trade safety for headline recall"},
        {"module":"tutoring-chatbot","target":"85% student relevance rating; grounded factual QA",
         "status":"student_review_pending","student_relevance":None,"retrieval":retrieval["test"],
         "fixture_model":llm.get("tutor",{}).get("output",{}).get("model_version"),
         "changes":["Hybrid knowledge retrieval","Scoped contradiction guard"],
         "limitations":["Cited extractive fallback remains possible; not every output is LLM-generated","Retrieval recall is not answer accuracy"]},
        {"module":"adaptive-difficulty","target":"SE <0.3 within 10 questions/topic",
         "status":"unreachable_with_current_prior_and_one_parameter_Rasch",
         "best_possible_se_at_10":1/math.sqrt(1+10*.25),"best_case_required_questions":41,
         "changes":["Uncertainty computed at final estimate","Honest minimum-budget notice"],
         "limits":"Actual item information can be lower; do not strengthen the prior merely to claim target convergence"},
        {"module":"engagement-detector","target":"63.59% external research reference; not a numeric proposal accuracy target",
         "status":"experimental_only; reference_not_met","applied_model":current_engagement["test_metrics"],
         "experiments":experiments,"candidate_promoted":False,
         "reason":"Three bounded candidates failed acceptance; requires data/architecture redesign, not blind fourth retuning"},
        {"module":"slide-summarizer","target":"Source-grounded summaries; operational faculty factuality gate >=4/5",
         "status":"faculty_factuality_pending","fixture":{"grounded":llm.get("summary",{}).get("output",{}).get("grounded"),
         "key_points":len(llm.get("summary",{}).get("output",{}).get("key_points",[])),
         "study_cards":len(llm.get("summary",{}).get("output",{}).get("study_cards",[]))},
         "changes":["Improved fact evidence bank and scoped contradiction guard"],"faculty_score":None},
    ]
    report={"generated_at":datetime.now(timezone.utc).isoformat(),"result":"partial_improvements; not_all_targets_met",
            "modules":modules,"vision_support":llm.get("vision"),
            "promoted_trained_weights":[],"implemented_source_improvements":True,
            "deployment":"Local source improvements only; website/EXE release details must be verified separately",
            "safety":"Keep teacher/advisor review, opt-in engagement and no automated disciplinary action",
            "limitations":["Historical engagement/PAN/UCI test sets have been evaluated previously; these are regression benchmarks, not newly unseen external cohorts.",
                           "Essay scorer shares seven prompt domains between train/validation/test; it is not an unseen-prompt or institutional result.",
                           "No faculty approvals, student ratings or four-week uplift results were fabricated.",
                           "No Gemini key was read or used, no public API quota consumed, and no model settings changed."]}
    output=ROOT/"data/evaluations/all-model-quality-20261013.json"
    output.write_text(json.dumps(report,indent=2))
    print(json.dumps({"result":report["result"],"modules":len(modules),"essay_candidate_pearson":r,
                      "essay_candidate_ci95":essay["pearson_ci95"],"quiz":modules[0]["diagnostics"],"report":str(output)},indent=2))


if __name__=="__main__":
    main()
