"""Select distinct, source-labelled teaching passages across whole lectures."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


# Keep passage selection and final teaching-quote validation in agreement.
TEACHING_PREDICATE_RE = re.compile(
    r"\b(?:is|are|has|have|can|cannot|may|must|only|because|corresponds?|becomes?|contributes?|blocked|maps?|using|solve|computes?|calculates?|count|get|recompute|convert|detect|describe|works|equal|assume|multiply|minimum|need|requires?|controls?|represents?|affects?|reduces?|estimates?|depends?|travels?|do|dimensions?|learns?|predicts?|fits?|selects?|updates?|occurs?|generalizes?|limits?|helps?|prevents?|divides?|trains?|combines?|classifies?|handles?|removes?|rejects?|includes?|excludes?)\b",
    re.I,
)


@dataclass(frozen=True)
class QuizEvidence:
    key: str
    source_name: str
    section_ref: str
    text: str
    focus: str
    context: str = ""


def normalized_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split()).casefold()


def _terms(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}", normalized_text(text))) - {
        "the", "and", "for", "with", "from", "this", "that", "slide", "page", "lecture",
    }


def build_evidence_bank(documents, topic: str) -> dict[str, list[QuizEvidence]]:
    """Rank substantive sections, retaining later slides and deduplicating animations.

    Visual evidence is associated with its native slide/page before selection.
    This is passage selection, not a generated fallback quiz.
    """
    topic_terms = _terms(topic) - {"course", "material", "generate", "make", "create", "questions", "question", "mcq", "mcqs", "attached"}
    bank = {}
    for document in documents:
        sections = re.split(r"(?=\[(?:Slide|Page) \d+\])|(?=\[Visual evidence from )", document.text)
        visuals: dict[str, list[str]] = {}
        native = []
        for section in sections:
            if section.startswith("[Visual evidence from "):
                marker = re.search(r"(?:Slide|Page) \d+", section)
                if marker:
                    visuals.setdefault(marker.group(), []).append(section)
            elif section.strip():
                native.append(section.strip())
        if len(native) == 1 and not re.match(r"\[(?:Slide|Page) \d+\]", native[0]):
            native = re.split(r"\n\s*\n|(?<=[.!?])\s+(?=[A-Z])", native[0])
            # Keep very short documents together so their related sentences
            # remain understandable (and still support small practice quizzes).
            if len(document.text) < 1600:
                native = [document.text]
        candidates = []
        for index, section in enumerate(native):
            marker = re.match(r"\[((?:Slide|Page) \d+)\]", section)
            ref = marker.group(1) if marker else f"Passage {index + 1}"
            body = section[marker.end():].strip() if marker else section
            lines = [line.strip() for line in body.splitlines() if line.strip()]
            if not lines or re.search(r"^(?:slide credits|overview|agenda|references|thank you)\b", lines[0], re.I):
                continue
            lines = [line for line in lines if not re.search(
                r"(?:https?://|www\.|copyright|all rights reserved|spring 20\d\d|\bdr\.|\bprof\.|university|^speaker notes:|^\d+$)", line, re.I)]
            body = "\n".join(lines)
            terms = _terms(body)
            if len(terms) < 4 or len(re.findall(r"[A-Za-z]+", body)) < 7:
                continue
            statements = TEACHING_PREDICATE_RE.findall(re.sub(r"[^.!?\n]*\?", " ", body))
            if not statements:
                continue
            context = section
            if visuals.get(ref):
                context += "\n\n" + "\n\n".join(visuals[ref])
            # A short preceding heading disambiguates steps titled "Algorithm"
            # or "Solution" without importing a whole unrelated lecture.
            if index and re.match(r"^(?:algorithm|solution|step|solving)\b", body, re.I):
                context = native[index - 1][:400] + "\n\n" + context
            score = 3 * len(topic_terms & terms) + min(len(statements), 5) * 2 + min(len(terms), 30) / 30
            aggregate_index = len(candidates)
            candidates.append((score, index, terms, QuizEvidence(
                key=f"{document.name}:{ref}", source_name=document.name, section_ref=ref,
                text=context[:3500], focus=" ".join(lines[:1])[:160],
            )))
            # A slide is not a single fact. Reserve its independently worded
            # statements separately, keeping exact quotations and the native
            # section reference. Dependent pronouns/steps remain in context.
            facts = re.split(r"(?<=[.!?])\s+(?=[A-Z])|\n(?=[•*–-]\s)", body)
            independent_facts = 0
            if len(facts) > 1:
                for fact_index, fact in enumerate(facts):
                    fact = fact.strip().lstrip("•*–- ")
                    fact_terms = _terms(fact)
                    if (len(fact_terms) < 4 or len(fact.split()) < 4 or fact.endswith("?")
                            or not TEACHING_PREDICATE_RE.search(fact)
                            or re.match(r"^(?:it|this|these|those|they|then|next|thus|therefore)\b", fact, re.I)):
                        continue
                    independent_facts += 1
                    candidates.append((score + .1, index, fact_terms, QuizEvidence(
                        key=f"{document.name}:{ref}:fact:{fact_index}", source_name=document.name,
                        section_ref=ref, text=fact, focus=fact[:160],
                    )))
            # All facts are already independently available. Reserving their
            # aggregate as another slot caused duplicate questions and wasted
            # bounded retries. Keep aggregates when visual/procedural context
            # or dependent statements carry additional evidence.
            if (independent_facts > 1 and independent_facts == len(facts)
                    and context == section and not visuals.get(ref)):
                candidates.pop(aggregate_index)
        selected = []
        signatures = []
        for _score, _index, terms, passage in sorted(candidates, key=lambda item: (-item[0], item[1])):
            if any(len(terms & previous) / max(len(terms | previous), 1) >= 0.8 for previous in signatures):
                continue
            selected.append(passage)
            signatures.append(terms)
        if not selected and document.text.strip():
            # Sparse text can still contain an explicitly documented short
            # fact; output validation decides whether it supports a question.
            selected = [QuizEvidence(document.name + ":all", document.name, "Document text", document.text[:3500], topic)]
        existing = bank.setdefault(document.name, [])
        keys = {passage.key for passage in existing}
        existing.extend(passage for passage in selected if passage.key not in keys)
    return bank


def take_evidence(bank: dict[str, list[QuizEvidence]], preferred_source: str, used: set[str]) -> QuizEvidence | None:
    order = [preferred_source] + [name for name in bank if name != preferred_source]
    for name in order:
        for passage in bank.get(name, []):
            # Different slides/lecture files can teach the same concept. A
            # distinct passage alone must not reserve a duplicate quiz slot.
            concept = "concept:" + normalized_text(re.sub(r"[^\w\s]", " ", passage.focus))
            if passage.key not in used and concept not in used:
                used.add(passage.key)
                used.add(concept)
                return passage
    return None
