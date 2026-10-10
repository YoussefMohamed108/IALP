from __future__ import annotations

import re

from .contracts import (
    GradingRequest,
    GradingResponse,
    QuizQuestion,
    QuizRequest,
    QuizResponse,
    RubricResult,
    StudyCard,
    SummaryRequest,
    SummaryResponse,
)


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if len(part.strip()) >= 12]


def _words(text: str) -> set[str]:
    return {word.lower() for word in re.findall(r"[A-Za-z][A-Za-z-]+", text) if len(word) > 2}


class InsufficientCourseText(ValueError):
    """The document contains too little readable teaching content to summarize."""


def _study_facts(documents, topic: str) -> list[tuple[str, str]]:
    """Rank substantive slide/page passages, ignoring credits and course metadata."""
    candidates = []
    topic_words = _words(topic) - {"course", "lecture", "summarize", "summary", "please", "about", "this", "that", "these", "those", "and", "based", "make", "create", "generate", "questions", "mcqs", "with", "from", "what", "which", "your", "the", "for", "into"}
    skipped = re.compile(
        r"\b(?:photo by|prepared for|text book|ref book|course grades|course project|spring 20\d\d|professor|room [a-z]?\d|university|lecture composed|hiring|recruitment|important note|what will be covered|in general,? computer vision does not work|fancy math|except in certain situations|typical perception pipeline|the parts that we are most interested in)\b",
        re.IGNORECASE,
    )
    for document in documents:
        sections = re.split(r"(?=\[(?:Slide|Page) \d+\])", document.text)
        for section in sections:
            lines = [line.strip().replace("\ufffd", "") for line in section.splitlines()]
            lines = [line for line in lines if line and not re.match(r"^\[(?:Slide|Page) \d+\]$", line)
                     and not line.startswith("Speaker notes:") and not skipped.search(line) and "?" not in line]
            if not lines:
                continue
            merged: list[str] = []
            for line in lines:
                if merged and len(line.split()) <= 10 and (re.match(r"[a-z]", line) or line.startswith("(")) and not merged[-1].endswith((".", "!", ":")):
                    merged[-1] += " " + line
                else:
                    merged.append(line)
            for part in (sentence for line in merged for sentence in re.split(r"(?<=[.!])\s+", line)):
                part = re.sub(r"\s+", " ", part).strip(" .;|-")
                words = re.findall(r"[A-Za-z][A-Za-z-]*", part)
                if not 3 <= len(words) <= 55:
                    continue
                if re.search(r"\b(?:copyright|all rights reserved|ass\. prof|dr\.|http|www\.|cse\d+|previous|following|we saw|now looks like|this means|center of the world|tilde means|there are)\b", part, re.I) or "?" in part or "\ufffd" in part or "%" in part or len(re.findall(r"\d", part)) > 2 or re.search(r"\b(?:a|an|the|of|to|for|from|with|is|or|e\.g)\.?$", part, re.I) or re.search(r"\b(?:we have|looks like|like this|written as|represent):$", part, re.I):
                    continue
                relevance = len(topic_words & _words(part))
                explanation = bool(re.search(r"\b(?:is|are|means|uses|helps|allows|provides|enables|consists|detects|represents|estimates|recognizes|gives|contains|works|transforms|matches|optimizes|computes|affects|affect|improves|reduces|combines|maps|projects|learn|learns|update|updates|have|has|may|correspond|relates|relate)\b", part, re.I))
                if not explanation:
                    continue
                definition = bool(re.search(r"\b(?:corresponds?|maps|means|consists|is defined|are defined|relates)\b", part, re.I))
                score = 3 * relevance + 2 * explanation + (3 if definition else 0) + min(len(words), 25) / 25
                candidates.append((score, part.rstrip(":"), document.name))
    candidates.sort(key=lambda entry: entry[0], reverse=True)
    seen: dict[str, set[str]] = {}
    selected = []
    for _, passage, name in candidates:
        signature = re.sub(r"\W+", " ", passage).casefold()
        tokens = _words(passage)
        if signature not in seen and all(len(tokens & prior) / max(min(len(tokens), len(prior)), 1) < 0.72 for prior in seen.values()):
            seen[signature] = tokens
            selected.append((passage, name))
    return selected


def summarize(request: SummaryRequest) -> SummaryResponse:
    sources = [document.name for document in request.documents]
    facts = _study_facts(request.documents, request.topic)
    if not facts:
        raise InsufficientCourseText("The material has too little readable teaching text for a trustworthy summary. Try a text-based lecture or a model that can interpret images.")
    key_points = [text for text, _ in facts[: request.max_key_points]]
    summary = ". ".join(point.rstrip(".:") for point in key_points[:3]) + "."
    cards = [StudyCard(front=_cloze_prompt(text), back=text, source_ref=name)
             for text, name in facts[: request.max_study_cards]]
    return SummaryResponse(summary=summary, key_points=key_points, study_cards=cards, sources=sources)


def _cloze_prompt(fact: str) -> str:
    masked, _ = _cloze_parts(fact)
    return f"Fill in the missing term: {masked.rstrip('.')}" if masked else "Recall the key term in this lecture statement."


def _cloze_parts(fact: str) -> tuple[str, str]:
    stopwords = {"the", "this", "that", "these", "those", "a", "an", "in", "on", "of", "to", "for", "with", "from", "and", "or", "general", "particular"}
    match = next((item for item in re.finditer(r"\b[A-Za-z][A-Za-z-]*\b", fact)
                  if len(item.group()) > 3 and item.group().casefold() not in stopwords), None)
    if match is None:
        return "", ""
    masked = fact[:match.start()] + "_____" + fact[match.end():]
    return masked, match.group()


def generate_quiz(request: QuizRequest) -> QuizResponse:
    sources = [document.name for document in request.documents]
    facts = _study_facts(request.documents, request.topic)
    if not facts:
        raise InsufficientCourseText(
            "No readable teaching points were found. Attach a lecture with text or select a course with uploaded material."
        )
    questions: list[QuizQuestion] = []
    for index in range(min(request.question_count, len(facts))):
        question_type = request.question_types[index % len(request.question_types)]
        bloom = request.bloom_levels[index % len(request.bloom_levels)]
        answer, source = facts[index]
        focus = " ".join(re.findall(r"[A-Za-z][A-Za-z-]*", answer)[:7]).lower()
        masked, target = _cloze_parts(answer)
        if question_type == "mcq":
            if len(facts) < 4 or not target:
                question_type = "short_answer"
        if question_type == "mcq":
            answer_terms = _words(answer)
            distractors = []
            for position, (other_fact, _) in enumerate(facts):
                if position == index:
                    continue
                for candidate in re.findall(r"[A-Za-z][A-Za-z-]*", other_fact):
                    key = candidate.casefold()
                    if len(candidate) > 3 and key not in answer_terms and key not in {word.casefold() for word in distractors}:
                        distractors.append(candidate)
                        break
                if len(distractors) == 3:
                    break
            if len(distractors) < 3:
                question_type = "short_answer"
            else:
                prompt = f"Complete the lecture statement: {masked.rstrip('.')}"
                options = distractors[:]
                options.insert(index % 4, target)
        if question_type == "short_answer":
            prompt = f"Complete and explain this lecture statement: {masked.rstrip('.')}" if masked else f"Explain the lecture point about {focus}."
            options = []
        elif question_type == "essay":
            prompt = f"Explain how the lecture's point about {focus} relates to {request.topic}."
            options = []
        questions.append(
            QuizQuestion(
                id=f"q{index + 1}",
                type=question_type,
                bloom=bloom,
                prompt=prompt,
                options=options,
                answer=target if question_type == "mcq" else answer,
                rationale=f"The expected answer is stated in {source}. Review the source before publishing this question.",
                source_refs=[source],
            )
        )
    return QuizResponse(title=f"Quiz: {request.topic}", questions=questions, sources=sources, grounded=bool(sources))


def grade(request: GradingRequest) -> GradingResponse:
    submission_words = _words(request.submission)
    # Keyword overlap cannot establish whether a negated statement is correct.
    # Keep the lexical fallback conservative and leave such answers to a teacher.
    contains_negation = bool(re.search(r"\b(?:not|never|cannot|can't|doesn't|isn't|without)\b", request.submission, re.I))
    results: list[RubricResult] = []
    for criterion in request.rubric:
        expected = _words(f"{criterion.description} {request.reference_answer}")
        matched = sorted(expected & submission_words)
        coverage = len(matched) / max(len(expected), 1)
        awarded = 0 if contains_negation else round(criterion.points * coverage, 2)
        results.append(
            RubricResult(
                name=criterion.name,
                max_points=criterion.points,
                awarded_points=awarded,
                feedback="Negated claims need teacher review; this lexical pre-score cannot judge their correctness." if contains_negation else "Relevant evidence detected; the teacher should confirm quality and context." if matched else "No clear supporting evidence was detected for this criterion.",
                evidence=matched[:8],
            )
        )
    raw_total = sum(item.awarded_points for item in results)
    rubric_total = sum(item.max_points for item in results)
    score = round(min(request.max_score, raw_total * request.max_score / max(rubric_total, 1)), 2)
    if rubric_total == request.max_score:
        score = round(raw_total, 2)
    reference_words = _words(request.reference_answer)
    confidence = round(min(0.95, 0.35 + 0.6 * len(reference_words & submission_words) / max(len(reference_words), 1)), 3)
    if contains_negation:
        confidence = min(confidence, 0.2)
    return GradingResponse(
        score=score,
        max_score=request.max_score,
        normalized_score=round(score / request.max_score, 4),
        confidence=confidence,
        rubric_results=results,
        feedback="Negated claims require teacher review; the lexical fallback cannot judge their correctness." if contains_negation else "This is an automated pre-score. Review the criterion evidence before publishing a grade.",
    )
