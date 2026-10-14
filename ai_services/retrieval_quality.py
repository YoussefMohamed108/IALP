"""Deterministic fusion of complementary dense and lexical retrieval ranks."""


def reciprocal_rank_fusion(rankings, constant=60):
    if constant <= 0:
        raise ValueError("Rank constant must be positive")
    scores = {}
    for ranking in rankings:
        seen = set()
        for rank, identifier in enumerate(ranking, start=1):
            if identifier not in seen:
                scores[identifier] = scores.get(identifier, 0.) + 1. / (constant + rank)
                seen.add(identifier)
    return sorted(scores, key=lambda identifier: (-scores[identifier], str(identifier)))


class LexicalIndex:
    def __init__(self, records):
        from sklearn.feature_extraction.text import TfidfVectorizer
        self.records = {row["chunk_id"]: row for row in records}
        self.identifiers = list(self.records)
        self.vectorizer = TfidfVectorizer(ngram_range=(1,2), stop_words="english", sublinear_tf=True, max_features=100000)
        texts = [self.records[key]["text"] for key in self.identifiers]
        analyzer = self.vectorizer.build_analyzer()
        self.matrix = self.vectorizer.fit_transform(texts) if any(analyzer(text) for text in texts) else None

    def rank(self, query, limit=50):
        import numpy as np
        if self.matrix is None:
            return []
        scores = (self.vectorizer.transform([query]) @ self.matrix.T).toarray()[0]
        return [(self.identifiers[index], float(scores[index]))
                for index in np.argsort(-scores)[:limit] if scores[index] > 0]
