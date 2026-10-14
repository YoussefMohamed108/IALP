from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


MODEL_VERSION = "baseline-0.1.0"
API_VERSION = "v1"


class SourceDocument(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    text: str = Field(min_length=1, max_length=250_000)
    mime_type: str | None = None


class HealthResponse(BaseModel):
    status: Literal["healthy"] = "healthy"
    module: str
    api_version: Literal["v1"] = API_VERSION
    model_version: str = MODEL_VERSION


class StudyCard(BaseModel):
    front: str
    back: str
    source_ref: str
    evidence_excerpt: str = Field(default="", max_length=800)
    source_section: str = ""


class SummaryCitation(BaseModel):
    point_index: int = Field(ge=0)
    source_ref: str
    evidence_excerpt: str = Field(max_length=800)
    source_section: str = ""


class SummaryRequest(BaseModel):
    topic: str = Field(default="Course material", min_length=2, max_length=200)
    documents: list[SourceDocument] = Field(min_length=1, max_length=5)
    max_key_points: int = Field(default=5, ge=1, le=10)
    max_study_cards: int = Field(default=5, ge=1, le=10)
    learning_preference: str = Field(default="", max_length=700)


class SummaryResponse(BaseModel):
    summary: str
    key_points: list[str]
    study_cards: list[StudyCard]
    key_point_sources: list[SummaryCitation] = Field(default_factory=list)
    sources: list[str]
    grounded: bool = True
    partial: bool = False
    notice: str = ""
    model_version: str = MODEL_VERSION


QuestionType = Literal["mcq", "short_answer", "essay"]
BloomLevel = Literal["remember", "understand", "apply"]


class QuizRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=200)
    documents: list[SourceDocument] = Field(default_factory=list, max_length=5)
    question_count: int = Field(default=6, ge=1, le=30)
    exclude_prompts: list[str] = Field(default_factory=list, max_length=30)
    question_types: list[QuestionType] = Field(default_factory=lambda: ["mcq", "short_answer", "essay"], min_length=1)
    bloom_levels: list[BloomLevel] = Field(default_factory=lambda: ["remember", "understand", "apply"], min_length=1)
    learning_preference: str = Field(default="", max_length=700)


class QuizQuestion(BaseModel):
    id: str
    type: QuestionType
    bloom: BloomLevel
    prompt: str
    options: list[str] = Field(default_factory=list)
    answer: str
    rationale: str
    source_refs: list[str]
    evidence_excerpt: str = Field(default="", max_length=800)
    source_sections: list[str] = Field(default_factory=list, max_length=5)


class QuizResponse(BaseModel):
    title: str
    questions: list[QuizQuestion]
    sources: list[str]
    grounded: bool = True
    model_version: str = MODEL_VERSION


class RubricCriterion(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=2, max_length=1000)
    points: float = Field(gt=0, le=10_000)


class GradingRequest(BaseModel):
    submission: str = Field(min_length=1, max_length=100_000)
    reference_answer: str = Field(default="", max_length=100_000)
    max_score: float = Field(default=100, gt=0, le=10_000)
    rubric: list[RubricCriterion] = Field(min_length=1, max_length=30)
    documents: list[SourceDocument] = Field(default_factory=list, max_length=5)

    @model_validator(mode="before")
    @classmethod
    def adapt_gateway_payload(cls, value):
        if not isinstance(value, dict):
            return value
        adapted = dict(value)
        if "submission" not in adapted and "text" in adapted:
            adapted["submission"] = adapted["text"]
        if not adapted.get("reference_answer") and adapted.get("documents"):
            adapted["reference_answer"] = "\n".join(document.get("text", "") for document in adapted["documents"])
        if not adapted.get("rubric"):
            if not str(adapted.get("reference_answer") or "").strip():
                raise ValueError("Provide a reference answer, course material, or an explicit rubric before grading")
            maximum = adapted.get("max_score", 100)
            adapted["rubric"] = [{"name": "Overall quality", "description": adapted.get("reference_answer") or "Accuracy, relevance, and clarity", "points": maximum}]
        return adapted


class RubricResult(BaseModel):
    name: str
    max_points: float
    awarded_points: float
    feedback: str
    evidence: list[str]


class GradingResponse(BaseModel):
    score: float
    max_score: float
    normalized_score: float
    confidence: float
    rubric_results: list[RubricResult]
    feedback: str
    requires_teacher_review: bool = True
    final_authority: Literal["teacher"] = "teacher"
    model_version: str = MODEL_VERSION


class DropoutFeatures(BaseModel):
    application_mode: float | None = Field(default=None, ge=0, le=100)
    application_order: float | None = Field(default=None, ge=0, le=20)
    course_code: float | None = Field(default=None, ge=0, le=100_000)
    daytime_attendance: float | None = Field(default=None, ge=0, le=1)
    previous_qualification: float | None = Field(default=None, ge=0, le=100)
    previous_qualification_grade: float | None = Field(default=None, ge=0, le=200)
    admission_grade: float | None = Field(default=None, ge=0, le=200)
    debtor: float | None = Field(default=None, ge=0, le=1)
    tuition_fees_up_to_date: float | None = Field(default=None, ge=0, le=1)
    scholarship_holder: float | None = Field(default=None, ge=0, le=1)
    units_credited: float | None = Field(default=None, ge=0, le=100)
    units_enrolled: float | None = Field(default=None, ge=0, le=100)
    units_evaluated: float | None = Field(default=None, ge=0, le=100)
    units_approved: float | None = Field(default=None, ge=0, le=100)
    average_grade: float | None = Field(default=None, ge=0, le=20)
    units_without_evaluations: float | None = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def require_first_semester_record(self):
        required = (self.units_enrolled, self.units_evaluated, self.units_approved, self.average_grade)
        if any(value is None for value in required):
            raise ValueError("Provide enrolled, evaluated, and approved units plus first-semester average grade")
        return self


class DropoutRequest(BaseModel):
    student_id: int | None = Field(default=None, ge=1)
    features: DropoutFeatures


class RiskFactor(BaseModel):
    feature: str
    label: str
    value: float
    shap_value: float
    direction: Literal["increases_risk", "reduces_risk"]
    explanation: str


class DropoutResponse(BaseModel):
    risk_probability: float = Field(ge=0, le=1)
    risk_level: Literal["low", "medium", "high"]
    warning_triggered: bool
    decision_threshold: float = Field(ge=0, le=1)
    base_probability: float = Field(ge=0, le=1)
    top_factors: list[RiskFactor]
    requires_advisor_review: bool = True
    model_version: str


class OriginalityRequest(BaseModel):
    text: str = Field(default="", max_length=250_000)
    submission_name: str = Field(default="Pasted submission", max_length=255)
    documents: list[SourceDocument] = Field(default_factory=list, max_length=10)
    include_ai_likelihood: bool = True

    @model_validator(mode="after")
    def use_first_document_as_submission(self):
        if self.text.strip():
            return self
        if not self.documents:
            raise ValueError("Paste submission text or upload a submission document")
        first, *references = self.documents
        self.text = first.text
        self.submission_name = first.name
        self.documents = references
        return self


class IntegrityMatch(BaseModel):
    source_name: str
    similarity: float = Field(ge=0, le=1)
    submission_start: int = Field(ge=0)
    submission_end: int = Field(ge=0)
    submission_excerpt: str
    source_excerpt: str
    method: Literal["exact_shingle", "near_text", "semantic_paraphrase"]


class OriginalityResponse(BaseModel):
    submission_name: str
    matched_text_percent: float = Field(ge=0, le=100)
    highest_source_similarity: float = Field(ge=0, le=1)
    matches: list[IntegrityMatch]
    reference_count: int = Field(ge=0)
    ai_likelihood: float | None = Field(default=None, ge=0, le=1)
    ai_assessment: Literal["not_assessed", "low", "inconclusive", "review_recommended"]
    ai_text_too_short: bool = False
    verdict: Literal["no_strong_match", "review_matches", "insufficient_references"]
    notice: str
    requires_teacher_review: bool = True
    final_authority: Literal["teacher"] = "teacher"
    model_version: str


class ConceptMastery(BaseModel):
    concept: str = Field(min_length=1, max_length=160)
    mastery: float = Field(default=0.5, ge=0, le=1)
    attempts: int = Field(default=0, ge=0)
    last_score: float | None = Field(default=None, ge=0, le=1)


class PathRequest(BaseModel):
    student_id: int | None = Field(default=None, ge=1)
    course_id: int | None = Field(default=None, ge=1)
    goal: str = Field(default="Improve the weakest course concepts", max_length=500)
    concepts: list[ConceptMastery] = Field(default_factory=list, max_length=200)
    peer_knowledge_states: list[dict[str, float]] = Field(default_factory=list, max_length=500)
    prerequisites: dict[str, list[str]] = Field(default_factory=dict)
    max_recommendations: int = Field(default=5, ge=1, le=10)
    strategy: Literal["adaptive", "gap_first", "peer_success"] = "adaptive"

    @model_validator(mode="before")
    @classmethod
    def adapt_gateway_payload(cls, value):
        if not isinstance(value, dict):
            return value
        adapted = dict(value)
        adapted.setdefault("goal", adapted.get("topic") or adapted.get("text") or "Improve the weakest course concepts")
        knowledge = adapted.pop("knowledge_state", None)
        if knowledge and not adapted.get("concepts"):
            adapted["concepts"] = [{"concept": name, "mastery": score} for name, score in knowledge.items()]
        return adapted


class PathStep(BaseModel):
    rank: int = Field(ge=1)
    concept: str
    current_mastery: float = Field(ge=0, le=1)
    priority_score: float = Field(ge=0, le=1)
    peer_success: float = Field(ge=0, le=1)
    prerequisites_ready: bool
    estimated_minutes: int = Field(ge=5, le=240)
    rationale: str


class PathResponse(BaseModel):
    recommendations: list[PathStep]
    strategy: str
    rationale_source: Literal["collaborative_filter", "gap_fallback"]
    cohort_size: int = Field(ge=0)
    experiment_variant: Literal["adaptive", "control"] = "adaptive"
    notice: str
    model_version: str


class TutorTurn(BaseModel):
    role: Literal["student", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)


class TutorRequest(BaseModel):
    question: str = Field(default="", max_length=4_000)
    student_id: int | None = Field(default=None, ge=1)
    course_id: int | None = Field(default=None, ge=1)
    documents: list[SourceDocument] = Field(default_factory=list, max_length=10)
    knowledge_state: dict[str, float] = Field(default_factory=dict)
    history: list[TutorTurn] = Field(default_factory=list, max_length=20)
    max_passages: int = Field(default=5, ge=1, le=8)
    mode: Literal["socratic", "explain", "hint"] = "socratic"
    learning_preference: str = Field(default="", max_length=700)

    @model_validator(mode="before")
    @classmethod
    def adapt_gateway_payload(cls, value):
        if not isinstance(value, dict):
            return value
        adapted = dict(value)
        adapted.setdefault("question", adapted.get("text") or adapted.get("topic") or "")
        return adapted

    @model_validator(mode="after")
    def validate_question(self):
        if len(self.question.strip()) < 2:
            raise ValueError("Ask a course question")
        return self


class RetrievedPassage(BaseModel):
    source_name: str
    excerpt: str
    relevance: float = Field(ge=0, le=1)


class TutorResponse(BaseModel):
    answer: str
    hints: list[str]
    follow_up_question: str
    citations: list[str]
    retrieved_passages: list[RetrievedPassage]
    grounded: bool
    confidence: float = Field(ge=0, le=1)
    notice: str
    model_version: str


class ItemResponse(BaseModel):
    item_id: str = Field(min_length=1, max_length=120)
    difficulty: float = Field(ge=-4, le=4)
    correct: bool


class CandidateItem(BaseModel):
    item_id: str = Field(min_length=1, max_length=120)
    difficulty: float = Field(ge=-4, le=4)
    prompt: str = Field(default="", max_length=4_000)


class DifficultyRequest(BaseModel):
    student_id: int | None = Field(default=None, ge=1)
    course_id: int | None = Field(default=None, ge=1)
    concept: str = Field(default="Course foundations", min_length=1, max_length=160)
    prior_ability: float = Field(default=0, ge=-4, le=4)
    prior_variance: float = Field(default=1.0, gt=0, le=16)
    responses: list[ItemResponse] = Field(default_factory=list, max_length=200)
    candidates: list[CandidateItem] = Field(default_factory=list, max_length=500)
    target_success_probability: float = Field(default=0.65, ge=0.5, le=0.9)

    @model_validator(mode="before")
    @classmethod
    def adapt_gateway_payload(cls, value):
        if not isinstance(value, dict):
            return value
        adapted = dict(value)
        adapted.setdefault("concept", adapted.get("topic") or adapted.get("text") or "Course foundations")
        return adapted


class DifficultyResponse(BaseModel):
    concept: str
    ability_estimate: float = Field(ge=-4, le=4)
    standard_error: float = Field(gt=0)
    mastery_probability: float = Field(ge=0, le=1)
    next_item: CandidateItem | None
    expected_success_probability: float | None = Field(default=None, ge=0, le=1)
    converged: bool
    response_count: int = Field(ge=0)
    notice: str
    model_version: str


class EngagementSignals(BaseModel):
    active_seconds: float = Field(default=0, ge=0, le=86_400)
    idle_seconds: float = Field(default=0, ge=0, le=86_400)
    focus_changes: int = Field(default=0, ge=0, le=10_000)
    response_latency_seconds: float | None = Field(default=None, ge=0, le=3_600)
    recent_accuracy: float | None = Field(default=None, ge=0, le=1)


class EngagementRequest(BaseModel):
    student_id: int | None = Field(default=None, ge=1)
    course_id: int | None = Field(default=None, ge=1)
    consent: bool = False
    image_base64: str | None = Field(default=None, max_length=3_000_000)
    image_frames_base64: list[str] | None = Field(default=None, max_length=8)
    image_frame_timestamps_ms: list[float] | None = Field(default=None, min_length=8, max_length=8)
    signals: EngagementSignals = Field(default_factory=EngagementSignals)

    @model_validator(mode="after")
    def require_observation(self):
        if self.image_frame_timestamps_ms is not None:
            import math
            times = self.image_frame_timestamps_ms
            if not self.image_frames_base64 or len(self.image_frames_base64) != 8:
                raise ValueError("A timed camera sample requires exactly eight frames")
            if any(not math.isfinite(value) or value < 0 for value in times):
                raise ValueError("Camera timestamps must be finite and nonnegative")
            if not 8000 <= times[-1] - times[0] <= 10000:
                raise ValueError("Camera samples must span about nine seconds")
            if any(not 700 <= end - start <= 1800 for start, end in zip(times, times[1:])):
                raise ValueError("Camera frames must be sampled at evenly spaced times")
        if self.consent and not (
            self.image_base64 or self.image_frames_base64
            or self.signals.active_seconds > 0 or self.signals.idle_seconds > 0
            or self.signals.focus_changes > 0
            or self.signals.response_latency_seconds is not None
            or self.signals.recent_accuracy is not None
        ):
            raise ValueError("At least one engagement signal or frame is required")
        return self


class EngagementResponse(BaseModel):
    engagement_index: float = Field(ge=0, le=1)
    status: Literal["engaged", "uncertain", "disengaged"]
    engagement_level: int = Field(ge=0, le=3)
    boredom_probability: float = Field(ge=0, le=1)
    confusion_probability: float = Field(ge=0, le=1)
    frustration_probability: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    signals_used: list[str]
    image_retained: Literal[False] = False
    notice: str
    model_version: str
