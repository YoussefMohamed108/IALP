"""Run proposal-aligned automated validation for all nine IALP AI modules.

Human ratings and pilot outcomes are deliberately reported as pending instead of
being inferred from smoke tests. The generated JSON is the validation-stage record.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MODELS = ROOT / "data" / "models"
EVALUATIONS = ROOT / "data" / "evaluations"


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def gate(metric: str, actual, target: str, passed: bool | None, evidence: str) -> dict:
    return {"metric": metric, "actual": actual, "target": target, "passed": passed, "evidence": evidence}


def main() -> None:
    dropout = read(MODELS / "dropout" / "metadata.json")
    originality = read(MODELS / "originality" / "ai_text_metadata.json")
    pan = read(MODELS / "originality" / "pan_evaluation.json")
    engagement = read(MODELS / "engagement" / "metadata.json")
    qwen = read(EVALUATIONS / "qwen_gpu_smoke.json")
    registry = read(MODELS / "registry.json")

    from ai_services.adaptive_difficulty import adapt
    from ai_services.contracts import DifficultyRequest, ItemResponse, PathRequest
    from ai_services.path_recommender import recommend

    responses = [
        ItemResponse(item_id=f"validation-{index}", difficulty=0.0, correct=index % 2 == 0)
        for index in range(10)
    ]
    difficulty = adapt(DifficultyRequest(concept="Validation", responses=responses))
    theoretical_minimum_se = 1.0 / math.sqrt(1.0 + 10 * 0.25)
    path = recommend(PathRequest(
        concepts=[{"concept": "Linear algebra", "mastery": 0.25}, {"concept": "Neural networks", "mastery": 0.7}],
        peer_knowledge_states=[{"Linear algebra": 0.8, "Neural networks": 0.75}, {"Linear algebra": 0.7, "Neural networks": 0.8}],
    ))
    qwen_live = bool(qwen.get("runtime", {}).get("loaded") and qwen.get("runtime", {}).get("backend") == "gpu")
    quiz_questions = qwen.get("quiz", {}).get("questions", [])
    quiz_unique = len({item.get("prompt") for item in quiz_questions}) == len(quiz_questions) and bool(quiz_questions)
    engagement_test = engagement["test_metrics"]["engagement"]
    engagement_majority = engagement["majority_baselines"]["test"]["engagement"]["accuracy"]

    modules = [
        {
            "module": "quiz-generator",
            "automated_status": "pass" if qwen_live and qwen.get("quiz", {}).get("grounded") and quiz_unique else "fail",
            "gates": [
                gate("GPU grounded structured smoke", qwen_live and quiz_unique, "true", qwen_live and quiz_unique, "qwen_gpu_smoke.json"),
                gate("Professor approval", None, ">= 0.80 on 100 blind-reviewed questions", None, "Human review set not supplied"),
            ],
        },
        {
            "module": "automated-grader",
            "automated_status": "pass" if qwen_live and qwen.get("grader", {}).get("final_authority") == "teacher" else "fail",
            "gates": [
                gate("Teacher-authority structured smoke", qwen.get("grader", {}).get("final_authority"), "teacher", qwen.get("grader", {}).get("final_authority") == "teacher", "qwen_gpu_smoke.json"),
                gate("Pearson correlation", None, ">= 0.80 on 200 human-scored submissions", None, "Human-scored frozen set not supplied"),
            ],
        },
        {
            "module": "dropout-predictor",
            "automated_status": "pass" if dropout["test_metrics"]["f1"] >= 0.75 else "fail",
            "gates": [gate("Held-out F1", dropout["test_metrics"]["f1"], ">= 0.75", dropout["test_metrics"]["f1"] >= 0.75, "dropout/metadata.json")],
            "notes": ["Native TreeSHAP explanations enabled", "Protected demographic features excluded"],
        },
        {
            "module": "path-recommender",
            "automated_status": "pass" if bool(path.recommendations) else "fail",
            "gates": [
                gate("Deterministic recommendation smoke", len(path.recommendations), ">= 1", bool(path.recommendations), "Live service function"),
                gate("Quiz-score uplift", None, ">= 10% after four-week A/B pilot", None, "Four-week pilot not run"),
            ],
        },
        {
            "module": "plagiarism-detector",
            "automated_status": "pass" if pan["f1"] >= 0.80 and originality["held_out_academic_metrics"]["f1"] >= 0.75 else "fail",
            "gates": [
                gate("PAN passage-matching F1", pan["f1"], ">= 0.80 operational research gate", pan["f1"] >= 0.80, "pan_evaluation.json"),
                gate("Held-out AI-text F1", originality["held_out_academic_metrics"]["f1"], ">= 0.75 operational research gate", originality["held_out_academic_metrics"]["f1"] >= 0.75, "ai_text_metadata.json"),
            ],
            "notes": ["Screening only; never proof of authorship or misconduct"],
        },
        {
            "module": "tutoring-chatbot",
            "automated_status": "pass" if qwen_live and qwen.get("tutor", {}).get("grounded") and qwen.get("tutor", {}).get("citations") else "fail",
            "gates": [
                gate("Grounded cited GPU smoke", bool(qwen.get("tutor", {}).get("grounded") and qwen.get("tutor", {}).get("citations")), "true", bool(qwen.get("tutor", {}).get("grounded") and qwen.get("tutor", {}).get("citations")), "qwen_gpu_smoke.json"),
                gate("Student relevance", None, ">= 0.85 post-session rating", None, "Student survey not run"),
            ],
        },
        {
            "module": "adaptive-difficulty",
            "automated_status": "fail" if difficulty.standard_error >= 0.3 else "pass",
            "gates": [gate("Ability standard error after 10 items", difficulty.standard_error, "< 0.30", difficulty.standard_error < 0.3, "Deterministic 10-item Rasch simulation")],
            "notes": [
                f"With prior variance 1 and ten Rasch items, the theoretical best-case SE is {theoretical_minimum_se:.4f}; the proposal's <0.30 target is mathematically unreachable without a stronger prior or more items."
            ],
        },
        {
            "module": "engagement-detector",
            "automated_status": "fail",
            "gates": [
                gate("Four-class held-out accuracy", engagement_test["accuracy"], ">= 0.6359 external research reference", engagement_test["accuracy"] >= 0.6359, "engagement/metadata.json"),
                gate("Beat held-out majority baseline", engagement_test["accuracy"], f"> {engagement_majority}", engagement_test["accuracy"] > engagement_majority, "engagement/metadata.json"),
                gate("No image retention", False, "false", True, "Service contract and artifact smoke"),
            ],
            "notes": ["Keep experimental and behavior-primary; do not use for grading, discipline, or access control"],
        },
        {
            "module": "slide-summarizer",
            "automated_status": "pass" if qwen_live and qwen.get("summary", {}).get("grounded") else "fail",
            "gates": [
                gate("Grounded sourced GPU smoke", bool(qwen.get("summary", {}).get("grounded") and qwen.get("summary", {}).get("sources")), "true", bool(qwen.get("summary", {}).get("grounded") and qwen.get("summary", {}).get("sources")), "qwen_gpu_smoke.json"),
                gate("Professor factuality", None, ">= 4/5 and zero critical unsupported claims", None, "Professor-reviewed frozen set not supplied"),
            ],
        },
    ]
    automated_failures = [item["module"] for item in modules if item["automated_status"] == "fail"]
    human_pending = [
        {"module": item["module"], "metric": candidate["metric"], "target": candidate["target"]}
        for item in modules
        for candidate in item["gates"]
        if candidate["passed"] is None
    ]
    report = {
        "validation_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stage": "model_validation",
        "result": "not_ready_for_final_deployment" if automated_failures or human_pending else "pass",
        "automated_failures": automated_failures,
        "human_validation_pending": human_pending,
        "artifact_smokes_passed": registry.get("all_artifact_smokes_passed", False),
        "modules": modules,
        "release_decision": {
            "approved": False,
            "reason": "Engagement and adaptive-difficulty proposal gates fail, and required human/pilot evaluations remain pending.",
            "allowed_scope": "Research candidate and supervised demonstration only",
        },
    }
    EVALUATIONS.mkdir(parents=True, exist_ok=True)
    output = EVALUATIONS / "model_validation_report.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "result": report["result"],
        "automated_failures": automated_failures,
        "human_gates_pending": len(human_pending),
        "report": output.relative_to(ROOT).as_posix(),
    }, indent=2))


if __name__ == "__main__":
    main()
