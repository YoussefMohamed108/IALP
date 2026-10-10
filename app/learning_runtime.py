from __future__ import annotations

import hashlib
import re
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from .knowledge_gateway import semantic_course_search
from .models import (
    AdaptiveResponse,
    ContentChunk,
    ContentDocument,
    CourseConcept,
    EngagementObservation,
    Enrollment,
    ExperimentAssignment,
    LearningInteraction,
    RecommendationEvent,
    Role,
    StudentConceptState,
    StudentProfile,
    TutorMessage,
    User,
)

CONTEXT_MODULES = {"quiz-generator", "automated-grader", "slide-summarizer", "tutoring-chatbot"}


def _student_id(user: User, payload: dict) -> int | None:
    if user.role == Role.STUDENT:
        return user.id
    value = payload.get("student_id")
    return int(value) if str(value or "").isdigit() else None


def _knowledge_state(db: Session, student_id: int | None, course_id: int | None) -> dict[str, float]:
    if student_id and course_id:
        rows = db.execute(
            select(CourseConcept.name, StudentConceptState.mastery)
            .join(StudentConceptState, StudentConceptState.concept_id == CourseConcept.id)
            .where(StudentConceptState.student_id == student_id, StudentConceptState.course_id == course_id)
        ).all()
        if rows:
            return {name: float(mastery) for name, mastery in rows}
    profile = db.get(StudentProfile, student_id) if student_id else None
    return {str(key): float(value) for key, value in (profile.knowledge_state if profile else {}).items() if isinstance(value, (int, float))}


def _lexical_documents(db: Session, course_id: int, query: str, limit: int = 8) -> list[dict]:
    terms = {term.casefold() for term in re.findall(r"[A-Za-z0-9]+", query) if len(term) > 1}
    rows = db.execute(
        select(ContentChunk, ContentDocument)
        .join(ContentDocument, ContentDocument.id == ContentChunk.document_id)
        .where(ContentChunk.course_id == course_id, ContentDocument.is_visible.is_(True), ContentDocument.status == "ready")
        .limit(800)
    ).all()
    ranked = []
    for chunk, document in rows:
        lowered = chunk.text.casefold()
        score = sum(lowered.count(term) for term in terms) if terms else 1
        if score:
            ranked.append((score, chunk.ordinal, chunk, document))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [
        {"name": document.original_name, "mime_type": document.mime_type or "text/plain", "text": chunk.text}
        for _score, _ordinal, chunk, document in ranked[:limit]
    ]


async def add_course_context(slug: str, payload: dict, course_id: int | None, db: Session) -> dict:
    if slug not in CONTEXT_MODULES or not course_id or payload.get("documents") or payload.get("context_selected"):
        return payload
    if slug in {"quiz-generator", "slide-summarizer"}:
        # These tools need lecture-wide coverage, not eight isolated retrieval
        # hits. Reuse the already-ingested chunks; never run vision again here.
        documents = list(db.scalars(select(ContentDocument).where(
            ContentDocument.course_id == course_id, ContentDocument.is_visible.is_(True),
            ContentDocument.status == "ready",
        ).order_by(ContentDocument.created_at.desc(), ContentDocument.id.desc()).limit(5)))
        result = []
        for document in documents:
            chunks = list(db.scalars(select(ContentChunk).where(
                ContentChunk.document_id == document.id, ContentChunk.course_id == course_id,
            ).order_by(ContentChunk.ordinal)))
            text = ""
            for chunk in chunks:
                # Chunking uses a 160-character overlap. Remove only an exact
                # matching suffix/prefix; never guess semantic equivalence.
                overlap = next((size for size in range(min(160, len(text), len(chunk.text)), 19, -1)
                                if text.endswith(chunk.text[:size])), 0)
                text += ("\n\n" if text and not overlap else "") + chunk.text[overlap:]
            if text.strip():
                result.append({"name": document.original_name, "mime_type": document.mime_type or "text/plain", "text": text[:250_000],
                               "image_count": document.image_count, "visual_status": document.visual_status, "visual_detail": document.visual_detail})
        return {**payload, "documents": result}
    query = str(payload.get("question") or payload.get("topic") or payload.get("text") or "course foundations")
    semantic = await semantic_course_search(course_id, query, 8)
    documents = [
        {"name": item.get("document_name", "Course material"), "mime_type": "text/plain", "text": item.get("text", "")}
        for item in semantic if item.get("text")
    ]
    if not documents:
        documents = _lexical_documents(db, course_id, query)
    # Contracts allow at most five documents, whereas retrieval returns eight
    # chunks. Group same-source hits rather than exceeding the tool contract.
    grouped = {}
    for document in documents:
        name = document["name"]
        if name not in grouped:
            grouped[name] = {**document, "text": ""}
        grouped[name]["text"] += ("\n\n" if grouped[name]["text"] else "") + document["text"]
    return {**payload, "documents": list(grouped.values())[:5]}


def _experiment_variant(db: Session, student_id: int | None) -> str:
    if student_id is None:
        return "adaptive"
    assignment = db.scalar(select(ExperimentAssignment).where(
        ExperimentAssignment.student_id == student_id,
        ExperimentAssignment.experiment == "learning-path-v1",
    ))
    if assignment:
        return assignment.variant
    digest = hashlib.sha256(f"learning-path-v1:{student_id}".encode()).digest()[0]
    variant = "control" if digest % 2 == 0 else "adaptive"
    db.add(ExperimentAssignment(student_id=student_id, experiment="learning-path-v1", variant=variant))
    return variant


def prepare_learning_payload(slug: str, payload: dict, course_id: int | None, user: User, db: Session) -> tuple[dict, int | None]:
    data = dict(payload)
    student_id = _student_id(user, data)
    if course_id:
        data["course_id"] = course_id
    if student_id:
        data["student_id"] = student_id
    knowledge = _knowledge_state(db, student_id, course_id)

    if slug == "path-recommender":
        concepts = list(db.scalars(select(CourseConcept).where(CourseConcept.course_id == course_id).order_by(CourseConcept.id))) if course_id else []
        data["concepts"] = [
            {"concept": concept.name, "mastery": knowledge[concept.name]} for concept in concepts if concept.name in knowledge
        ] or [{"concept": name, "mastery": mastery} for name, mastery in knowledge.items()]
        data["prerequisites"] = {concept.name: concept.prerequisites for concept in concepts}
        peers: list[dict[str, float]] = []
        if course_id:
            for peer_id in db.scalars(select(Enrollment.student_id).where(Enrollment.course_id == course_id)):
                if peer_id != student_id:
                    state = _knowledge_state(db, peer_id, course_id)
                    if state:
                        peers.append(state)
        data["peer_knowledge_states"] = peers[:500]
        variant = _experiment_variant(db, student_id)
        data["strategy"] = "gap_first" if variant == "control" else data.get("strategy", "adaptive")
    elif slug == "tutoring-chatbot":
        data["knowledge_state"] = knowledge
        # An explicitly empty history starts a new private chat. Do not pull
        # unrelated tutoring turns from other conversations in that course.
        if student_id and course_id and "history" not in data:
            messages = list(db.scalars(
                select(TutorMessage).where(TutorMessage.student_id == student_id, TutorMessage.course_id == course_id)
                .order_by(TutorMessage.created_at.desc()).limit(20)
            ))
            data["history"] = [{"role": message.role, "content": message.content} for message in reversed(messages)]
    elif slug == "adaptive-difficulty":
        concept = str(data.get("concept") or data.get("topic") or data.get("text") or "Course foundations")[:160]
        data["concept"] = concept
        state = None
        if student_id and course_id:
            state = db.scalar(
                select(StudentConceptState).join(CourseConcept, CourseConcept.id == StudentConceptState.concept_id)
                .where(StudentConceptState.student_id == student_id, StudentConceptState.course_id == course_id, CourseConcept.name == concept)
            )
        data["prior_ability"] = state.ability if state else 0.0
        responses = []
        if student_id and course_id:
            past = list(db.scalars(
                select(AdaptiveResponse).where(AdaptiveResponse.student_id == student_id, AdaptiveResponse.course_id == course_id, AdaptiveResponse.concept == concept)
                .order_by(AdaptiveResponse.created_at.desc()).limit(200)
            ))
            responses = [{"item_id": item.item_id, "difficulty": item.difficulty, "correct": item.correct} for item in reversed(past)]
        if data.get("answer_correct") is not None:
            responses.append({
                "item_id": str(data.get("item_id") or f"manual-{uuid4().hex[:12]}"),
                "difficulty": float(data.get("item_difficulty", 0.0)),
                "correct": bool(data["answer_correct"]),
            })
        data["responses"] = responses
        # Only real, published candidate questions may be recommended.
        data.setdefault("candidates", [])
    elif slug == "engagement-detector":
        if not student_id:
            raise ValueError("Engagement processing is available only for a student account")
        profile = db.get(StudentProfile, student_id)
        data["consent"] = bool(profile and profile.webcam_consent)
        data.setdefault("signals", {})
    return data, student_id


def persist_learning_result(slug: str, payload: dict, result: dict, course_id: int | None, student_id: int | None, db: Session) -> None:
    if not student_id:
        return
    if slug == "adaptive-difficulty" and not result.get("response_count"):
        return
    if slug == "path-recommender" and course_id:
        recommendations = result.get("recommendations") or []
        db.add(RecommendationEvent(
            student_id=student_id, course_id=course_id, strategy=result.get("strategy", "adaptive"),
            variant=result.get("experiment_variant", "adaptive"), recommendations=recommendations,
            selected_concept=recommendations[0].get("concept") if recommendations else None,
        ))
    elif slug == "tutoring-chatbot" and course_id:
        session_key = str(payload.get("session_key") or f"student-{student_id}-course-{course_id}")[:64]
        question = str(payload.get("question") or payload.get("text") or payload.get("topic") or "")
        db.add_all([
            TutorMessage(session_key=session_key, student_id=student_id, course_id=course_id, role="student", content=question, citations=[]),
            TutorMessage(session_key=session_key, student_id=student_id, course_id=course_id, role="assistant", content=str(result.get("answer", "")), citations=result.get("citations") or []),
        ])
    elif slug == "adaptive-difficulty" and course_id:
        responses = payload.get("responses") or []
        if payload.get("answer_correct") is not None and responses:
            latest = responses[-1]
            db.add(AdaptiveResponse(
                student_id=student_id, course_id=course_id, concept=result.get("concept", "Course foundations"),
                item_id=latest["item_id"], difficulty=float(latest["difficulty"]), correct=bool(latest["correct"]),
                ability_after=float(result.get("ability_estimate", 0)), standard_error=float(result.get("standard_error", 1)),
            ))
        concept_name = str(result.get("concept", "Course foundations"))[:160]
        concept = db.scalar(select(CourseConcept).where(CourseConcept.course_id == course_id, CourseConcept.name == concept_name))
        if concept is None:
            concept = CourseConcept(course_id=course_id, name=concept_name)
            db.add(concept)
            db.flush()
        state = db.scalar(select(StudentConceptState).where(StudentConceptState.student_id == student_id, StudentConceptState.concept_id == concept.id))
        if state is None:
            state = StudentConceptState(student_id=student_id, course_id=course_id, concept_id=concept.id)
            db.add(state)
        state.ability = float(result.get("ability_estimate", 0))
        state.standard_error = float(result.get("standard_error", 1))
        state.mastery = float(result.get("mastery_probability", 0.5))
        state.attempts = int(result.get("response_count", 0))
        state.correct_responses = sum(bool(item.get("correct")) for item in (payload.get("responses") or []))
        profile = db.get(StudentProfile, student_id)
        if profile:
            updated = dict(profile.knowledge_state or {})
            updated[concept_name] = state.mastery
            profile.knowledge_state = updated
    elif slug == "engagement-detector":
        db.add(EngagementObservation(
            student_id=student_id, course_id=course_id, engagement_index=float(result["engagement_index"]),
            status=result["status"], dimensions={key: result.get(key) for key in ("boredom_probability", "confusion_probability", "frustration_probability", "confidence")},
            signals_used=result.get("signals_used") or [], model_version=result.get("model_version", "unknown"), image_retained=False,
        ))
        profile = db.get(StudentProfile, student_id)
        if profile:
            profile.engagement_index = float(result["engagement_index"])
    if slug in {"path-recommender", "tutoring-chatbot", "adaptive-difficulty", "engagement-detector"}:
        db.add(LearningInteraction(
            student_id=student_id, course_id=course_id, module=slug, event_type="module_completed",
            concept=str(result.get("concept") or "")[:160] or None,
            score=float(result.get("mastery_probability", result.get("engagement_index", 0))) if slug in {"adaptive-difficulty", "engagement-detector"} else None,
            details={"model_version": result.get("model_version"), "source": "ai_job"},
        ))
