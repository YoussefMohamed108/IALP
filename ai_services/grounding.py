"""Shared conservative evidence checks, not semantic accuracy scores."""
from __future__ import annotations

import re

from .quiz_evidence import normalized_text

GROUNDING_STOPWORDS = {
    "about", "after", "also", "because", "before", "could", "does", "from", "have",
    "into", "more", "only", "that", "their", "there", "these", "this", "those",
    "through", "using", "which", "while", "with", "would",
}


def _content_terms(value: str) -> set[str]:
    return {word for word in re.findall(r"[a-z]{4,}", value.casefold()) if word not in GROUNDING_STOPWORDS}


def _supported_claim(value: str, source_text: str) -> bool:
    """Conservative lexical guard; a citation alone is not evidence of support."""
    terms = _content_terms(value)
    source = _content_terms(source_text)
    if not terms or "\ufffd" in value or not _numbers_supported(value, source_text) or not _coordinate_relations_supported(value, source_text) or not _negation_supported(value, source_text):
        return False
    shared = terms & source
    return len(shared) >= min(2, len(terms)) and len(shared) / len(terms) >= 0.65


def _negation_supported(value: str, source_text: str) -> bool:
    """Catch near-identical claims whose negation is reversed.

    This is a narrow contradiction check, not a semantic entailment model.
    Only compare strongly overlapping clauses; avoid mixing different facts
    from a long document into one document-level negation flag.
    """
    negative = re.compile(r"\b(?:not|never|cannot)\b|\b\w+n['’]t\b", re.I)
    def stemmed(text):
        return {word[:-1] if word.endswith("s") else word for word in _content_terms(text)}
    boundary = r"[.!?;\n]+|\b(?:and|but)\s+(?=(?:must|should|will|can|cannot|does|do|is|are|never|not)\b)"
    evidence_clauses = re.split(boundary, source_text, flags=re.I)
    for claim in re.split(boundary, value, flags=re.I):
        terms = stemmed(claim)
        matches = [clause for clause in evidence_clauses if len(terms) >= 2 and
                   len(terms & stemmed(clause)) / len(terms) >= .8]
        if matches and not any(bool(negative.search(claim)) == bool(negative.search(clause)) for clause in matches):
            return False
    return True


def _coordinate_relations_supported(value: str, source: str) -> bool:
    """Compare directed coordinate mappings, not merely overlapping keywords.

    Do not impose a textbook decomposition: the lecture may explicitly separate
    perspective projection from intrinsic parameters or use combined matrices.
    Only reject a direction contradicted by mappings actually stated in evidence.
    """
    def mappings(text):
        text = text.casefold().replace('\u2013', '-').replace('\u2192', '->')
        roles = list(re.finditer(r'\b(intrinsic|extrinsic)(?: camera)? parameters\b', text))
        pairs = {}
        for index, role in enumerate(roles):
            end = roles[index + 1].start() if index + 1 < len(roles) else len(text)
            segment = text[role.end():min(end, role.end() + 250)].split('.')[0]
            pattern = r'\b(world|camera|image|sensor|pixel)(?: coordinate(?:s| system)?| space)?\s*(?:-\s*to\s*-|\s+into\s+|\s+to\s+|->)\s*(world|camera|image|sensor|pixel)\b'
            pairs.setdefault(role.group(1), set()).update(re.findall(pattern, segment))
        return pairs
    evidence = mappings(source)
    return all(not evidence.get(role) or pairs <= evidence[role] for role, pairs in mappings(value).items())


def _numbers_supported(value: str, source: str) -> bool:
    value, source = normalized_text(value), normalized_text(source)
    if not set(re.findall(r"\d+(?:\.\d+)?", value)) <= set(re.findall(r"\d+(?:\.\d+)?", source)):
        return False
    dimensions = lambda text: {re.sub(r"\s+|×", lambda match: "x" if match.group() == "×" else "", item)
                               for item in re.findall(r"\b\d+\s*[x×]\s*\d+\b", text)}
    if not dimensions(value) <= dimensions(source):
        return False
    def assignments(text):
        roles = list(re.finditer(r"\b((?:intrinsic|extrinsic)(?: camera)? parameters|perspective projection|homography matrix|camera matrix)\b", text))
        result = {}
        for dimension in re.finditer(r"\b\d+\s*[x×]\s*\d+\b", text):
            if not roles:
                continue
            distance = lambda role: max(role.start() - dimension.end(), dimension.start() - role.end(), 0)
            role = min(roles, key=distance)
            if distance(role) <= 45:
                result.setdefault(role.group(), set()).update(dimensions(dimension.group()))
        return result
    source_assignments = assignments(source)
    return all(role not in source_assignments or assigned <= source_assignments[role]
               for role, assigned in assignments(value).items())


def summary_is_readable(text: str) -> bool:
    """Reject recurring slide-fragment failures; not a factual accuracy score."""
    words = re.findall(r"\w+", text, re.UNICODE)
    if len(words) < 5:
        return False
    if re.search(r"\b(?:the previous camera matrix is for|the following is the standard camera matrix we saw|what does the lecture say about)\b", text, re.I):
        return False
    grams = [tuple(word.casefold() for word in words[index:index + 5]) for index in range(len(words) - 4)]
    return len(set(grams)) >= len(grams) * .7


def _repeated_quiz_prompt(terms: set[str], earlier: list[set[str]]) -> bool:
    return not terms or any(
        len(terms & previous) / len(terms | previous) >= 0.7
        or (len(terms & previous) >= 5
            and len(terms & previous) / min(len(terms), len(previous)) >= 0.85)
        for previous in earlier
    )
