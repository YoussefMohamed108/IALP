"""Exercise every Qwen-backed route against a running unified GPU server."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import httpx


BASE_URL = "http://127.0.0.1:8010"
DOCUMENT = {
    "name": "neural-networks-lecture.pdf",
    "mime_type": "application/pdf",
    "text": (
        "A neural network learns weighted representations from examples. "
        "Backpropagation computes gradients of the loss with respect to model weights. "
        "Gradient descent uses those gradients to update the weights and reduce loss."
    ),
}


def request(client: httpx.Client, path: str, payload: dict) -> dict:
    response = client.post(path, json=payload)
    response.raise_for_status()
    result = response.json()
    if result.get("model_version") == "baseline-0.1.0":
        raise RuntimeError(f"{path} degraded to the baseline instead of using the GPU model")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with httpx.Client(base_url=BASE_URL, timeout=180) as client:
        runtime = client.get("/health").json()
        if not runtime.get("loaded") or runtime.get("device") == "CPU":
            raise RuntimeError(f"GPU server is not loaded on CUDA: {runtime}")
        results = {
            "runtime": runtime,
            "summary": request(
                client,
                "/summary/predict",
                {"topic": "Neural networks", "documents": [DOCUMENT], "max_key_points": 3, "max_study_cards": 2},
            ),
            "quiz": request(
                client,
                "/quiz/predict",
                {
                    "topic": "Neural networks",
                    "documents": [DOCUMENT],
                    "question_count": 3,
                    "question_types": ["mcq", "short_answer", "essay"],
                    "bloom_levels": ["remember", "understand", "apply"],
                },
            ),
            "grader": request(
                client,
                "/grader/predict",
                {
                    "submission": "Backpropagation computes loss gradients and gradient descent uses them to update weights.",
                    "reference_answer": DOCUMENT["text"],
                    "max_score": 10,
                    "rubric": [
                        {"name": "Backpropagation", "description": "Explains gradient computation", "points": 5},
                        {"name": "Optimization", "description": "Explains the weight update", "points": 5},
                    ],
                },
            ),
            "tutor": request(
                client,
                "/tutor/predict",
                {"question": "How does backpropagation help learning?", "documents": [DOCUMENT], "mode": "socratic"},
            ),
        }
    if results["tutor"]["answer"].strip().casefold() in {"text", "answer", "response"} or results["tutor"]["confidence"] <= 0:
        raise RuntimeError("Tutor returned a placeholder or unsupported confidence")
    if len({question["prompt"] for question in results["quiz"]["questions"]}) != len(results["quiz"]["questions"]):
        raise RuntimeError("Quiz returned duplicate prompts")
    if results["grader"]["final_authority"] != "teacher":
        raise RuntimeError("Grader bypassed the required teacher-review control")
    rendered = json.dumps(results, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
