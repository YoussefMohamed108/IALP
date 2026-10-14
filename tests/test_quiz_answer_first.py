import pytest
import json
from ai_services.contracts import QuizRequest
from ai_services.gpu_backend import use_backend
from ai_services.model_tasks import generate_quiz


class DraftBackend:
    enabled = strict_errors = supports_schema = supports_answer_first_quiz = True
    model_version = "test-answer-first"

    def generate_json(self, **kwargs):
        if "correct_options" in kwargs.get("response_schema",{}).get("properties",{}):
            candidate=json.loads(kwargs["user_prompt"].split("CANDIDATE_JSON\n")[1])
            correct=candidate["options"].index(candidate["evidence"])
            return {"option_reasoning":["Checked"]*4,"correct_options":[correct],"question_answerable":True,"reason":"Supported by the given matrix dimensions."}
        return {"question":"Which dimensions describe the camera projection matrix?",
                "distractors":["A matrix with 4 rows and 3 columns.","A matrix with 2 rows and 2 columns.",
                               "A matrix with 4 rows and 4 columns."],
                "answer":"A fabricated model answer that must never be used"}


def test_answer_first_quiz_keeps_correct_answer_and_citation_owned_by_server():
    fact="The camera projection matrix has dimensions 3 x 4."
    with use_backend(DraftBackend()):
        result=generate_quiz(QuizRequest(topic="Camera matrices",question_count=1,question_types=["mcq"],
            bloom_levels=["remember"],documents=[{"name":"camera.pdf","text":fact}]))
    question=result.questions[0]
    assert question.answer==fact and question.rationale==fact
    assert question.answer in question.options and len(question.options)==4
    assert question.evidence_excerpt==fact and question.source_refs==["camera.pdf"]


def test_answer_first_retries_placeholder_distractors_without_showing_them():
    class PlaceholderOnce(DraftBackend):
        calls=0
        def generate_json(self, **kwargs):
            self.calls+=1
            if self.calls==1:
                return {"question":"Which dimensions describe the camera projection matrix?","distractors":["A","B","C"]}
            return super().generate_json(**kwargs)
    with use_backend(PlaceholderOnce()):
        result=generate_quiz(QuizRequest(topic="Camera",question_count=1,question_types=["mcq"],
            documents=[{"name":"camera.pdf","text":"The camera projection matrix has dimensions 3 x 4."}]))
    assert len(result.questions)==1
    assert not any(option in {"A","B","C","D"} for option in result.questions[0].options)


def test_blind_review_rejects_multiple_correct_choices_and_repairs_only_that_question():
    class AmbiguousOnce(DraftBackend):
        reviewed=False
        def generate_json(self, **kwargs):
            if "correct_options" in kwargs.get("response_schema",{}).get("properties",{}):
                if not self.reviewed:
                    self.reviewed=True
                    return {"option_reasoning":["Checked"]*4,"correct_options":[0,2],"question_answerable":True,"reason":"Two equivalent answers are correct."}
                return super().generate_json(**kwargs)
            draft=super().generate_json(**kwargs)
            if not self.reviewed:
                draft["distractors"][0]="Three rows and four columns."
            return draft
    with use_backend(AmbiguousOnce()):
        result=generate_quiz(QuizRequest(topic="Camera",question_count=1,question_types=["mcq"],
            documents=[{"name":"camera.pdf","text":"The camera projection matrix has dimensions 3 x 4."}]))
    assert "Three rows and four columns." not in result.questions[0].options


def test_fact_pool_keeps_short_complete_teaching_statements():
    from ai_services.quiz_evidence import build_evidence_bank
    from ai_services.contracts import SourceDocument
    fact="Validation data selects model hyperparameters."
    bank=build_evidence_bank([SourceDocument(name="lecture",text=fact)],"ML")
    assert any(item.text==fact for item in bank["lecture"])


def test_review_cannot_accept_cosmetic_duplicate_answer_or_answer_in_stem():
    from ai_services.quiz_answer_first import QuestionDraft, draft_error
    fact="Recall is true positives divided by actual positives."
    draft=QuestionDraft(question="How is recall calculated?",distractors=[
        "Recall is true positives divided by total actual positives.",
        "Recall is false positives divided by true positives.",
        "Recall is true negatives divided by actual negatives."])
    assert draft_error(draft,fact,[]) is not None
    draft=QuestionDraft(question=f"What does '{fact}' mean?",distractors=["One wrong answer", "Another wrong answer", "A third wrong answer"])
    assert draft_error(draft,fact,[]) is not None


def test_quota_failure_stops_without_spending_repair_budget():
    from ai_services.gpu_backend import ModelBackendError
    class QuotaBackend(DraftBackend):
        calls=0
        def generate_json(self, **kwargs):
            self.calls+=1
            raise ModelBackendError("Gemini quota or rate limit reached.")
    backend=QuotaBackend()
    with use_backend(backend),pytest.raises(ModelBackendError,match="quota"):
        generate_quiz(QuizRequest(topic="Camera",question_count=1,question_types=["mcq"],
            documents=[{"name":"camera.pdf","text":"The camera projection matrix has dimensions 3 x 4."}]))
    assert backend.calls==1


def test_fact_pool_removes_formula_debris_and_dependent_fragments():
    from ai_services.quiz_answer_first import fact_pool
    text="""[Slide 1]
Camera projection
R-C; 0 1
Perspective projection maps 3D points to 2D image points.
[Slide 2]
We can write everything into a single projection:
[Slide 3]
Do both simultaneously using RANSAC.
"""
    facts=fact_pool(QuizRequest(topic="camera",documents=[{"name":"lecture","text":text}]))
    assert [fact.text for fact in facts]==["Perspective projection maps 3D points to 2D image points."]


def test_stem_must_not_reveal_the_defining_answer():
    from ai_services.quiz_answer_first import QuestionDraft,draft_error
    draft=QuestionDraft(question="How should features be described according to the Multi-scale oriented patch descriptor?",
        distractors=["Use a single scale.","Use only image intensity.","Use non-oriented patches."])
    assert draft_error(draft,"Describe features using the Multi-scale oriented patch descriptor.",[]) is not None


def test_uncertain_visual_transcriptions_are_not_reserved_as_facts():
    from ai_services.quiz_answer_first import fact_pool
    text="""[Slide 1]
The camera projection matrix has dimensions 3 x 4.
[Visual evidence from Slide 1]
Visible equation (verify layout): P = KR[I| - C]
"""
    facts=fact_pool(QuizRequest(topic="camera",documents=[{"name":"lecture","text":text}]))
    assert facts and all("verify layout" not in fact.text for fact in facts)
    assert all(fact.context for fact in facts)
