from __future__ import annotations

from dataclasses import dataclass
import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .contracts import IntegrityMatch, SourceDocument


SENTENCE_RE = re.compile(r"[^.!?\n]+(?:[.!?]+|$)", re.MULTILINE)
WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)?")


@dataclass(frozen=True)
class Segment:
    text: str
    start: int
    end: int


def words(text: str) -> list[str]:
    return [match.group(0).lower() for match in WORD_RE.finditer(text)]


def segments(text: str, *, minimum_words: int = 7) -> list[Segment]:
    result = []
    for match in SENTENCE_RE.finditer(text):
        value = match.group(0).strip()
        if len(words(value)) >= minimum_words:
            leading = len(match.group(0)) - len(match.group(0).lstrip())
            result.append(Segment(value, match.start() + leading, match.end()))
    # Long unpunctuated passages are divided into bounded word windows.
    if not result and len(words(text)) >= minimum_words:
        matches = list(WORD_RE.finditer(text))
        for offset in range(0, len(matches), 35):
            window = matches[offset:offset + 45]
            if len(window) >= minimum_words:
                result.append(Segment(text[window[0].start():window[-1].end()], window[0].start(), window[-1].end()))
    return result[:500]


def shingle_set(text: str, size: int = 7) -> set[tuple[str, ...]]:
    tokens = words(text)
    return {tuple(tokens[index:index + size]) for index in range(max(0, len(tokens) - size + 1))}


def find_matches(
    submission: str,
    references: list[SourceDocument],
    *,
    limit: int = 20,
    semantic_model=None,
    semantic_encoder=None,
    semantic_threshold: float = 0.70,
) -> tuple[float, float, list[IntegrityMatch]]:
    target_segments = segments(submission)
    if not target_segments or not references:
        return 0.0, 0.0, []
    reference_segments: list[tuple[str, Segment]] = []
    for document in references:
        reference_segments.extend((document.name, segment) for segment in segments(document.text))
    if not reference_segments:
        return 0.0, 0.0, []

    corpus = [segment.text for segment in target_segments] + [segment.text for _, segment in reference_segments]
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=1, sublinear_tf=True, max_features=45_000)
    matrix = vectorizer.fit_transform(corpus)
    similarities = cosine_similarity(matrix[:len(target_segments)], matrix[len(target_segments):])
    semantic_similarities = None
    if semantic_encoder is not None or semantic_model is not None:
        embeddings = semantic_encoder(corpus) if semantic_encoder is not None else semantic_model.encode(corpus, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
        semantic_similarities = np.asarray(embeddings[:len(target_segments)]) @ np.asarray(embeddings[len(target_segments):]).T
    row_indexes = np.arange(len(target_segments))
    lexical_indexes = np.argmax(similarities, axis=1)
    lexical_scores = similarities[row_indexes, lexical_indexes]
    semantic_indexes = np.argmax(semantic_similarities, axis=1) if semantic_similarities is not None else None
    semantic_scores = semantic_similarities[row_indexes, semantic_indexes] if semantic_similarities is not None else None
    target_shingles = [shingle_set(segment.text) for segment in target_segments]
    reference_shingles = [shingle_set(segment.text) for _, segment in reference_segments]
    evidence: list[IntegrityMatch] = []
    covered: list[tuple[int, int]] = []
    highest = 0.0
    for target_index, target in enumerate(target_segments):
        reference_index = int(lexical_indexes[target_index])
        lexical_score = float(lexical_scores[target_index])
        semantic_score = float(semantic_scores[target_index]) if semantic_scores is not None else 0.0
        is_semantic = semantic_indexes is not None and semantic_score >= semantic_threshold and semantic_score > lexical_score
        if is_semantic:
            reference_index = int(semantic_indexes[target_index])
        score = semantic_score if is_semantic else lexical_score
        source_name, source = reference_segments[reference_index]
        exact = bool(target_shingles[target_index] & reference_shingles[reference_index])
        if not exact and lexical_score < 0.62 and not is_semantic:
            continue
        highest = max(highest, score)
        method = "exact_shingle" if exact else "semantic_paraphrase" if is_semantic else "near_text"
        evidence.append(IntegrityMatch(
            source_name=source_name,
            similarity=round(score, 4),
            submission_start=target.start,
            submission_end=target.end,
            submission_excerpt=target.text[:600],
            source_excerpt=source.text[:600],
            method=method,
        ))
        covered.append((target.start, target.end))

    merged: list[list[int]] = []
    for start, end in sorted(covered):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    matched_chars = sum(end - start for start, end in merged)
    coverage = min(100.0, matched_chars / max(len(submission), 1) * 100)
    evidence.sort(key=lambda item: item.similarity, reverse=True)
    return round(coverage, 2), round(highest, 4), evidence[:limit]
