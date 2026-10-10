from scripts import benchmark_shared_model as benchmark


def test_benchmark_reports_duplicate_concepts_and_unreviewed_accuracy():
    assert hasattr(benchmark, "quiz_quality_metrics"), "Quality metrics are missing"
    question = {"prompt": "What do extrinsic parameters represent?", "options": ["A", "B", "C", "D"],
                "answer": "A", "rationale": "Camera pose", "source_refs": ["camera.pdf"], "evidence_excerpt": "Camera pose"}
    other = {**question, "prompt": "What is the definition of extrinsic parameters?"}
    metrics = benchmark.quiz_quality_metrics({"questions": [question, other], "sources": ["camera.pdf", "other.pdf"]}, 10)
    assert metrics["question_count"] == 2 and not metrics["complete"]
    assert metrics["duplicate_concepts"] == 1
    assert metrics["source_coverage"] == 1 and metrics["expected_sources"] == 2
    assert metrics["independent_semantic_accuracy"] is None


def test_benchmark_flags_invalid_choice_sets():
    assert hasattr(benchmark, "quiz_quality_metrics"), "Quality metrics are missing"
    metrics = benchmark.quiz_quality_metrics({"questions": [{"prompt": "Question?", "options": ["A", "A", "B", "C"],
                                                           "answer": "Z"}], "sources": []}, 1)
    assert metrics["structural_errors"] == 1
