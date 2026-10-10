"""Run frozen Phase 1 JSONL cases and report proposal-aligned metrics."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import statistics
import time

import httpx


ROUTES = {
    "slide-summarizer": "/summary/predict",
    "quiz-generator": "/quiz/predict",
    "automated-grader": "/grader/predict",
}


def pearson(left: list[float], right: list[float]) -> float | None:
    if len(left) < 2 or len(left) != len(right):
        return None
    left_mean = statistics.fmean(left)
    right_mean = statistics.fmean(right)
    numerator = sum((x - left_mean) * (y - right_mean) for x, y in zip(left, right, strict=True))
    denominator = math.sqrt(
        sum((x - left_mean) ** 2 for x in left) * sum((y - right_mean) ** 2 for y in right)
    )
    return numerator / denominator if denominator else None


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round((len(ordered) - 1) * fraction))]


def load_cases(path: Path) -> list[dict]:
    cases = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        value = json.loads(line)
        if value.get("module") not in ROUTES or not isinstance(value.get("payload"), dict):
            raise ValueError(f"Invalid module or payload on line {line_number}")
        cases.append(value)
    return cases


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("cases", type=Path, help="JSONL file of frozen evaluation cases")
    parser.add_argument("--url", default="http://127.0.0.1:8010")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    cases = load_cases(args.cases)
    latencies: dict[str, list[float]] = defaultdict(list)
    grader_ai: list[float] = []
    grader_human: list[float] = []
    grader_errors: list[float] = []
    quiz_reviews: list[bool] = []
    summary_factuality: list[float] = []
    failures = []

    with httpx.Client(base_url=args.url, timeout=180) as client:
        runtime = client.get("/health").json()
        for index, case in enumerate(cases, start=1):
            started = time.perf_counter()
            try:
                response = client.post(ROUTES[case["module"]], json=case["payload"])
                response.raise_for_status()
                result = response.json()
                if result.get("model_version") == "baseline-0.1.0":
                    raise RuntimeError("candidate degraded to baseline")
            except Exception as exc:  # keep evaluating the frozen set after a failed case
                failures.append({"case": index, "module": case["module"], "error": str(exc)})
                continue
            latencies[case["module"]].append((time.perf_counter() - started) * 1000)
            if case["module"] == "automated-grader" and "human_score" in case:
                grader_ai.append(float(result["score"]))
                grader_human.append(float(case["human_score"]))
                grader_errors.append(abs(grader_ai[-1] - grader_human[-1]))
            if case["module"] == "quiz-generator" and "professor_approved" in case:
                quiz_reviews.append(bool(case["professor_approved"]))
            if case["module"] == "slide-summarizer" and "professor_factuality" in case:
                summary_factuality.append(float(case["professor_factuality"]))

    report = {
        "runtime": runtime,
        "cases": len(cases),
        "failures": failures,
        "latency_ms": {
            module: {"count": len(values), "p50": round(percentile(values, 0.5) or 0, 2), "p95": round(percentile(values, 0.95) or 0, 2)}
            for module, values in latencies.items()
        },
        "automated_grader": {
            "reviewed": len(grader_human),
            "pearson": round(value, 4) if (value := pearson(grader_ai, grader_human)) is not None else None,
            "mae": round(statistics.fmean(grader_errors), 4) if grader_errors else None,
            "proposal_gate": "pearson >= 0.80",
        },
        "quiz_generator": {
            "reviewed": len(quiz_reviews),
            "professor_approval_rate": round(statistics.fmean(quiz_reviews), 4) if quiz_reviews else None,
            "proposal_gate": "approval >= 0.80 on 100 blind-reviewed questions",
        },
        "slide_summarizer": {
            "reviewed": len(summary_factuality),
            "mean_professor_factuality": round(statistics.fmean(summary_factuality), 4) if summary_factuality else None,
            "proposal_gate": "mean factuality >= 4/5 and no critical unsupported claims",
        },
    }
    rendered = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
