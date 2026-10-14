import pandas as pd
import pytest
import json


def test_behavioral_counts_are_exact_across_csv_chunks(tmp_path):
    from scripts.train_dropout_model import aggregate_vle

    source = tmp_path / "studentVle.csv"
    pd.DataFrame([
        {"code_module": "AAA", "code_presentation": "2013J", "id_student": 1,
         "id_site": site, "date": day, "sum_click": clicks}
        for site, day, clicks in [(10, 1, 2), (10, 1, 3), (11, 2, 5), (10, 1, 7)]
    ]).to_csv(source, index=False)
    import scripts.train_dropout_model as training
    original = pd.read_csv
    # Exercise the real aggregator with forced small chunks, not fabricated stats.
    from unittest.mock import patch
    with patch.object(training.pd, "read_csv", lambda path, **kwargs: original(path, **{**kwargs, "chunksize": 2})):
        row = aggregate_vle(source).iloc[0]
    assert row["total_clicks_60d"] == 17
    assert row["active_days_60d"] == 2
    assert row["resources_used_60d"] == 2


def test_adaptive_reports_honest_minimum_question_budget():
    from ai_services.adaptive_difficulty import adapt
    from ai_services.contracts import DifficultyRequest, ItemResponse

    response = adapt(DifficultyRequest(responses=[
        ItemResponse(item_id=str(i), difficulty=0, correct=i % 2 == 0) for i in range(10)
    ]))
    assert not response.converged
    assert response.standard_error == pytest.approx((1 / 3.5) ** .5, abs=1e-6)
    assert "41" in response.notice and "ten" in response.notice.lower()


def test_m4_loader_accepts_blank_lines_and_raw_bloom_review_schema(tmp_path):
    from scripts.train_ai_text_detector import load_m4

    path = tmp_path / "peerread_bloomz.jsonl"
    path.write_text(json.dumps({"human_reviews": ["Human essay. " * 30],
                               "bloom_reviews": ["Machine essay. " * 30]}) + "\n\n", encoding="utf8")
    texts, labels = load_m4(path, seed=42)
    assert len(texts) == 2 and sorted(labels) == [0, 1]


def test_grounding_rejects_reversed_negation():
    from ai_services.model_tasks import _supported_claim

    assert not _supported_claim("Gradient descent does not update weights.", "Gradient descent updates weights.")
    assert not _supported_claim("Gradient descent updates weights.", "Gradient descent does not update weights.")
    assert _supported_claim("Gradient descent updates weights.", "Gradient descent updates weights.")


def test_positive_fact_is_not_rejected_by_separate_negative_clause():
    from ai_services.model_tasks import _supported_claim

    assert _supported_claim("Test data estimates generalization.",
                            "Test data estimates generalization and must not be used for model selection.")


def test_quiz_wrapper_does_not_bypass_contradiction_guard():
    from ai_services.model_tasks import _supported_quiz_claim

    assert not _supported_quiz_claim("Gradient descent does not update weights.", "Gradient descent updates weights.")


def test_grader_does_not_award_points_with_fabricated_or_empty_evidence():
    from ai_services.gpu_backend import use_backend, ModelBackendError
    from ai_services.contracts import GradingRequest
    from ai_services.model_tasks import grade

    class FabricatingModel:
        enabled = True
        strict_errors = True
        model_version = "test-grading-contract"

        def generate_json(self, **kwargs):
            return {"score": 10, "max_score": 10, "normalized_score": 1,
                    "confidence": .9, "rubric_results": [{"name": "Accuracy", "max_points": 10,
                    "awarded_points": 10, "feedback": "Correct", "evidence": ["", "Invented answer"]}],
                    "feedback": "Correct", "requires_teacher_review": True, "final_authority": "teacher"}

    request = GradingRequest(submission="I do not know.", reference_answer="Photosynthesis uses sunlight.",
                             max_score=10, rubric=[{"name":"Accuracy", "description":"Correct explanation", "points":10}])
    with use_backend(FabricatingModel()), pytest.raises(ModelBackendError, match="evidence"):
        grade(request)


def test_learning_path_does_not_invent_peer_statistics():
    from ai_services.path_recommender import recommend
    from ai_services.contracts import PathRequest

    response = recommend(PathRequest(concepts=[{"concept":"Linear algebra", "mastery":.2}]))
    assert "similar learners average" not in response.recommendations[0].rationale
    assert "No peer" in response.recommendations[0].rationale


def test_lexical_index_handles_content_without_vocabulary():
    from ai_services.retrieval_quality import LexicalIndex

    assert LexicalIndex([{"chunk_id":1,"text":"the and a"}]).rank("the") == []


def test_quiz_evidence_reserves_distinct_facts_not_only_distinct_slides():
    from ai_services.quiz_evidence import build_evidence_bank, take_evidence
    from ai_services.contracts import SourceDocument

    text = ("[Slide 1] Supervised learning learns a mapping from labeled examples. "
            "Classification predicts a discrete class label. Regression predicts a continuous numeric value.\n"
            "[Slide 2] Training data fits model parameters to examples. Validation data selects model hyperparameters. "
            "Test data estimates generalization on unseen samples.\n"
            "[Slide 3] Precision is true positives divided by predicted positives. Recall is true positives divided by actual positives. "
            "F1 is the harmonic mean of precision and recall.\n"
            "[Slide 4] Overfitting occurs when models generalize poorly to unseen data. Regularization limits overfitting by penalizing complexity.\n"
            "[Slide 5] Gradient descent updates model parameters to reduce loss. Backpropagation computes gradients using the chain rule.")
    bank = build_evidence_bank([SourceDocument(name="lecture", text=text)], "ML quiz")
    used = set()
    selected = [take_evidence(bank,"lecture",used) for _ in range(10)]
    assert all(selected), "Multiple valid teaching facts on the same slide must remain available"
    assert len({item.key for item in selected}) == 10


def test_self_contained_slide_facts_do_not_also_reserve_duplicate_aggregate():
    from ai_services.quiz_evidence import build_evidence_bank
    from ai_services.contracts import SourceDocument

    text = ("[Slide 1] Precision is true positives divided by predicted positives. "
            "Recall is true positives divided by actual positives. "
            "F1 is the harmonic mean of precision and recall.")
    passages = build_evidence_bank([SourceDocument(name="lecture", text=text)], "ML quiz")["lecture"]
    assert len(passages) == 3, "A fully split slide must not reserve those same facts again as an aggregate"
    assert all(":fact:" in item.key for item in passages)


def test_quiz_schema_locks_repair_to_requested_type_level_and_id():
    from ai_services.gpu_backend import use_backend
    from ai_services.contracts import QuizRequest
    from ai_services.model_tasks import generate_quiz

    class StructuredModel:
        enabled=True
        strict_errors=True
        supports_schema=True
        model_version="structured-test"
        def generate_json(self, response_schema, **kwargs):
            props=response_schema["$defs"]["QuizQuestion"]["properties"]
            assert props["type"]["enum"]==["mcq"]
            assert props["bloom"]["enum"]==["apply"]
            assert props["id"]["enum"]==["q1"]
            return {"title":"Camera","questions":[{"id":"q1","type":"mcq","bloom":"apply",
                "prompt":"Which matrix size maps a homogeneous 3D point into an image?", "options":["3x4","4x3","2x2","4x4"],
                "answer":"3x4","rationale":"The camera projection matrix is 3x4.","evidence_id":props["evidence_id"]["enum"][0]}]}
    with use_backend(StructuredModel()):
        result=generate_quiz(QuizRequest(topic="Cameras",question_count=1,question_types=["mcq"],bloom_levels=["apply"],
                                        documents=[{"name":"camera","text":"The camera projection matrix is 3x4 and maps homogeneous 3D points into images."}]))
    assert len(result.questions)==1


def test_teaching_fact_validator_accepts_ordinary_ml_predicates():
    from ai_services.model_tasks import _teaching_quote

    assert _teaching_quote("Classification predicts a discrete class, while regression predicts a continuous value.")
    assert _teaching_quote("Regularization and early stopping help limit overfitting.")
    assert not _teaching_quote("chair window person laptop")


def test_local_quiz_uses_provider_reliability_batch_preference(monkeypatch):
    from ai_services.model_tasks import _quiz_batch_size
    from types import SimpleNamespace

    monkeypatch.delenv("IALP_QUIZ_BATCH_SIZE",raising=False)
    assert _quiz_batch_size(SimpleNamespace(supports_schema=True,preferred_quiz_batch_size=1))==1
    assert _quiz_batch_size(SimpleNamespace(supports_schema=True))==3
    monkeypatch.setenv("IALP_QUIZ_BATCH_SIZE","2")
    assert _quiz_batch_size(SimpleNamespace(supports_schema=True,preferred_quiz_batch_size=1))==2
