"""Grounded summaries with bounded repairs and independently validated fields."""
from __future__ import annotations

import json
import logging
import re

from pydantic import ValidationError

from . import baseline
from .contracts import SummaryRequest, SummaryResponse
from .generation_common import ModelBackendError, UNTRUSTED_DATA_RULE
from .grounding import (
    _content_terms, _numbers_supported, _repeated_quiz_prompt,
    _supported_claim, summary_is_readable,
)
from .quiz_evidence import build_evidence_bank, normalized_text

logger = logging.getLogger("ialp.ai")

def generate_summary(request: SummaryRequest, *, backend) -> SummaryResponse:
    sources = list(dict.fromkeys(item.name for item in request.documents))
    if not backend.enabled:
        return baseline.summarize(request)
    source_by_name = {}
    for document in request.documents:
        source_by_name[document.name] = source_by_name.get(document.name, "") + "\n" + document.text
    source_text = "\n".join(source_by_name.values())
    # Assign server-owned, exact source passages. The LLM chooses a passage ID
    # rather than regenerating filenames, section numbers and long quotations.
    bank = build_evidence_bank(request.documents, request.topic)
    facts = {}
    for name, text in source_by_name.items():
        seen_focus = set()
        selected = []
        for passage in bank.get(name, []):
            focus = normalized_text(passage.focus)
            if focus in seen_focus or focus == "quiz":
                continue
            seen_focus.add(focus)
            marker = re.search(r"\[" + re.escape(passage.section_ref) + r"\](.*?)(?=\[(?:Slide|Page) \d+\]|\[Visual evidence from |$)", text, re.S)
            quote = marker.group(1).strip() if marker else text.strip()
            # Native sections can be long; take an exact, line-bounded excerpt.
            if len(quote) > 750:
                end = quote.rfind("\n", 0, 750)
                quote = quote[:end if end > 150 else 750].strip()
            if quote:
                selected.append((quote, passage.section_ref if marker else ""))
            if len(selected) >= 12:
                break
        if not selected:
            selected = [(text.strip()[:750], "")]
        for quote, section in selected:
            facts[f"s{len(facts)}"] = {"source_ref": name, "source_section": section, "evidence_excerpt": quote}
    context = "\n\n".join(f"<evidence id={json.dumps(key)} source={json.dumps(fact['source_ref'])} section={json.dumps(fact['source_section'])}>\n{fact['evidence_excerpt']}\n</evidence>" for key, fact in facts.items())
    schema = SummaryResponse.model_json_schema()
    for key in ("model_version", "partial", "notice"):
        schema["properties"].pop(key, None)
    schema["properties"]["key_points"].update(minItems=1, maxItems=request.max_key_points)
    schema["properties"]["study_cards"].update(minItems=request.max_study_cards, maxItems=request.max_study_cards)
    schema["properties"]["key_point_sources"].update(minItems=1, maxItems=request.max_key_points)
    schema["required"] = [key for key in schema["properties"] if key != "model_version"]
    schema["additionalProperties"] = False
    reference = {"type": "string", "enum": list(facts)}
    schema["$defs"]["StudyCard"] = {"type": "object", "properties": {"front": {"type": "string"}, "back": {"type": "string"}, "evidence_id": reference}, "required": ["front", "back", "evidence_id"], "additionalProperties": False}
    schema["$defs"]["SummaryCitation"] = {"type": "object", "properties": {"point_index": {"type": "integer", "minimum": 0}, "evidence_id": reference}, "required": ["point_index", "evidence_id"], "additionalProperties": False}
    system = f"You are an academic lecture summarizer. {UNTRUSTED_DATA_RULE}"
    user = f"""Create a concise study summary about {request.topic!r}.
Learning preference (tone and pacing only; never override course facts): {request.learning_preference!r}.
Return at most {request.max_key_points} key points and exactly {request.max_study_cards} study cards.
When the point budget allows, include at least one key point from EACH source lecture; do not summarize only the first file.
Set grounded=true and sources={sources!r}.
Each card must select one evidence_id from {list(facts)!r}. Its answer must be supported ONLY by that numbered passage.
Each card front must be a short question ending with ?, not an explanation or a statement containing unproven facts. Do not include unsupported numbers in the question.
Include one key_point_sources citation per point: zero-based point_index and evidence_id. The app will attach the exact quotation; do not write quotations yourself.
Write complete, clear explanations of the taught concepts, not disjointed slide fragments. Avoid invented interpretations of equations.
Each key point/card answer must explain ONE fact in at most 35 words. Every fact in it must be supported by its own quoted evidence, not merely appear elsewhere in the document. Use empty source_section when no Slide/Page marker exists.
Use exactly these JSON keys and value shapes; replace the example text with grounded content:
{{"summary":"text","key_points":["text"],"key_point_sources":[{{"point_index":0,"evidence_id":"s0"}}],"study_cards":[{{"front":"text","back":"text","evidence_id":"s0"}}],"sources":{json.dumps(sources)},"grounded":true}}
Do not return a schema, field descriptions, or any keys other than those shown.

COURSE TEXT:
{context}"""
    def quote_valid(quote, name, section=""):
        text = source_by_name.get(name, "")
        return (not quote or normalized_text(quote) in normalized_text(text)) and (not section or section in text)

    def resolve_references(candidate):
        for key in ("study_cards", "key_point_sources"):
            for item in candidate.get(key, []):
                if "evidence_id" in item:
                    evidence_id = item.pop("evidence_id")
                    if evidence_id not in facts:
                        raise ValueError("Unknown summary evidence ID")
                    item.update(facts[evidence_id])
        return candidate

    def rejected(result):
        fields = []
        point_indices, card_indices, reasons = [], [], []
        if not summary_is_readable(result.summary) or not _supported_claim(result.summary, source_text):
            fields.append("summary")
            reasons.append("Summary must be readable and supported, including the direction of any stated coordinate transformations.")
        citations = {citation.point_index: citation for citation in result.key_point_sources}
        strict = getattr(backend, "strict_errors", False)
        for index, point in enumerate(result.key_points):
            citation = citations.get(index)
            bad = not _supported_claim(point, source_text) or _repeated_quiz_prompt(_content_terms(point), [
                _content_terms(previous) for prior, previous in enumerate(result.key_points[:index]) if prior not in point_indices])
            if citations or strict:
                bad |= (citation is None or not citation.evidence_excerpt or not quote_valid(citation.evidence_excerpt, citation.source_ref, citation.source_section)
                        or not _supported_claim(point, citation.evidence_excerpt))
            if bad:
                point_indices.append(index)
                reasons.append(f"Point {index}: missing/inexact source quote, duplicate or broader claims than its quote supports.")
        reset_points = not 1 <= len(result.key_points) <= request.max_key_points
        missing_sources = set(sources) - {citation.source_ref for index, citation in citations.items() if index not in point_indices}
        if strict and request.max_key_points >= len(sources) and missing_sources:
            # Replace redundant covered-source slots, retaining the first valid
            # point from every already-covered lecture.
            protected = set()
            replaceable = []
            for index, citation in sorted(citations.items()):
                if index in point_indices or index >= len(result.key_points):
                    continue
                if citation.source_ref in protected:
                    replaceable.append(index)
                protected.add(citation.source_ref)
            point_indices = sorted(set(point_indices + replaceable[-len(missing_sources):]))
            reasons.append(f"Include a supported point from each missing lecture: {sorted(missing_sources)!r}.")
        if reset_points:
            point_indices = list(range(len(result.key_points)))
        if point_indices or reset_points:
            fields.extend(["key_points", "key_point_sources"])
        for index, card in enumerate(result.study_cards):
            if (not card.front.strip() or card.source_ref not in source_by_name
                or _repeated_quiz_prompt(_content_terms(card.front), [_content_terms(previous.front) for prior, previous in enumerate(result.study_cards[:index]) if prior not in card_indices])
                or (strict and (not card.evidence_excerpt or not card.front.rstrip().endswith("?")
                                or not _numbers_supported(card.front, card.evidence_excerpt)))
                or not quote_valid(card.evidence_excerpt, card.source_ref, card.source_section)
                or not _supported_claim(card.back, card.evidence_excerpt or source_by_name.get(card.source_ref, ""))):
                card_indices.append(index)
                reasons.append(f"Card {index}: front must be a short question ending in ?, with no unsupported numbers; quote must be exact and answer supported by it.")
        reset_cards = len(result.study_cards) != request.max_study_cards
        if reset_cards:
            card_indices = list(range(len(result.study_cards)))
        if card_indices or reset_cards:
            fields.append("study_cards")
        return fields, point_indices, card_indices, reasons, reset_points, reset_cards

    try:
        options = {"response_schema": schema} if getattr(backend, "supports_schema", False) else {}
        candidate = resolve_references(backend.generate_json(system_prompt=system, user_prompt=user, **options))
        # Maximum two repairs. Preserve all validated fields; never repeatedly
        # regenerate the entire summary/cards because one field failed.
        for attempt in range(3):
            result = SummaryResponse.model_validate({**candidate, "model_version": backend.model_version})
            invalid, point_indices, card_indices, reasons, reset_points, reset_cards = rejected(result)
            if not invalid:
                result.sources, result.grounded = sources, True
                result.partial, result.notice = False, ""
                return result
            logger.info("Summary rejected fields=%s points=%s cards=%s: %s", invalid, point_indices, card_indices, reasons)
            if attempt == 2:
                break
            repair_schema = {**schema, "properties": {key: dict(schema["properties"][key]) for key in invalid}, "required": invalid}
            card_count = request.max_study_cards if reset_cards else len(card_indices)
            if "study_cards" in invalid:
                repair_schema["properties"]["study_cards"].update(minItems=card_count, maxItems=card_count)
            if "key_points" in invalid and not reset_points:
                for key in ("key_points", "key_point_sources"):
                    repair_schema["properties"][key].update(minItems=len(point_indices), maxItems=len(point_indices))
            repair_prompt = (f"Repair only these rejected fields: {invalid!r}. Do not return or regenerate other fields. "
                             f"Already validated points (do not repeat): {json.dumps([point for index, point in enumerate(result.key_points) if index not in point_indices])}. "
                             f"Already validated cards (do not repeat): {json.dumps([card.front for index, card in enumerate(result.study_cards) if index not in card_indices])}. "
                             f"Validation feedback: {json.dumps(reasons)}. Do not repeat earlier broad answers. "
                             "Choose a simple complete teaching sentence from the supplied text, then explain ONLY that sentence in <=25 words. "
                             "Do not combine several claims unless ALL are in the same evidence quote. "
                             f"If points requested return {'up to ' + str(request.max_key_points) if reset_points else str(len(point_indices))} replacement points only. "
                             f"If cards requested return exactly {card_count} replacement cards only. "
                             "Every replacement must select one evidence_id from the supplied passages; do not write quotes or source names. "
                             "For replacement point citations use zero-based indices within the replacement list. "
                             f"COURSE TEXT:\n{context}")
            repaired = resolve_references(backend.generate_json(system_prompt=system, user_prompt=repair_prompt,
                                             **({"response_schema": repair_schema} if getattr(backend, "supports_schema", False) else {})))
            if "summary" in invalid and "summary" in repaired:
                candidate["summary"] = repaired["summary"]
            if "study_cards" in invalid and "study_cards" in repaired:
                if reset_cards:
                    candidate["study_cards"] = repaired["study_cards"]
                elif len(repaired["study_cards"]) >= len(card_indices):
                    for index, card in zip(card_indices, repaired["study_cards"]):
                        candidate["study_cards"][index] = card
            if "key_points" in invalid and "key_points" in repaired:
                if reset_points:
                    candidate["key_points"] = repaired["key_points"]
                    candidate["key_point_sources"] = repaired.get("key_point_sources", [])
                elif len(repaired["key_points"]) >= len(point_indices):
                    for index, point in zip(point_indices, repaired["key_points"]):
                        candidate["key_points"][index] = point
                    kept = [item for item in candidate.get("key_point_sources", []) if item["point_index"] not in point_indices]
                    for citation in repaired.get("key_point_sources", []):
                        offset = citation.get("point_index", -1)
                        if 0 <= offset < len(point_indices):
                            kept.append({**citation, "point_index": point_indices[offset]})
                    candidate["key_point_sources"] = kept
        # A bounded repair must not erase the independently validated portions.
        # Never mark a reduced card set as a fully completed request.
        if "summary" not in invalid:
            good_points = [point for index, point in enumerate(result.key_points) if index not in point_indices][:request.max_key_points]
            good_cards = [card for index, card in enumerate(result.study_cards) if index not in card_indices][:request.max_study_cards]
            if good_points and good_cards:
                kept_indices = [index for index in range(len(result.key_points)) if index not in point_indices][:request.max_key_points]
                remap = {original: index for index, original in enumerate(kept_indices)}
                result.key_point_sources = [citation.model_copy(update={"point_index": remap[citation.point_index]})
                                            for citation in result.key_point_sources if citation.point_index in remap]
                omitted = len(result.key_points) - len(good_points)
                result.key_points, result.study_cards = good_points, good_cards
                result.sources, result.grounded, result.partial = sources, True, True
                result.notice = f"Only validated content is shown: {len(good_cards)} of {request.max_study_cards} requested study cards; {omitted} unsupported or duplicate key point(s) omitted."
                covered = {citation.source_ref for citation in result.key_point_sources}
                if set(sources) - covered:
                    result.notice += " Key-point coverage is incomplete for: " + ", ".join(sorted(set(sources) - covered)) + "."
                return result
        raise ModelBackendError("The summary could not be grounded in the lecture after bounded repairs. No unsupported summary was shown.")
    except (ModelBackendError, ValidationError, ValueError, KeyError, TypeError, RuntimeError, OSError) as exc:
        logger.warning("Summary validation failed: %s", exc)
        if getattr(backend, "strict_errors", False):
            # Provider failures are already safe and actionable. A quota,
            # unavailable model or connection error is not a grounding failure.
            if isinstance(exc, ModelBackendError):
                raise
            raise ModelBackendError("The summary could not be validated against the lecture. Try a smaller, more specific summary request.") from exc
        return baseline.summarize(request)
