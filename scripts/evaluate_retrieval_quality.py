"""Validation-selected MiniLM + lexical fusion, evaluated on BEIR SciFact.

This is a retrieval diagnostic, not an educational factuality/approval score.
"""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_services.retrieval_quality import reciprocal_rank_fusion


def retrieval_metrics(rankings, relevance):
    recall, ndcg = [], []
    for key, truth in relevance.items():
        ranking = rankings[key]
        recall.append(len(set(ranking[:5]) & truth) / len(truth))
        dcg = sum(1 / math.log2(index + 2) for index, doc in enumerate(ranking[:10]) if doc in truth)
        ideal = sum(1 / math.log2(index + 2) for index in range(min(10, len(truth))))
        ndcg.append(dcg / ideal)
    return {"recall_at_5": float(np.mean(recall)), "ndcg_at_10": float(np.mean(ndcg)), "queries": len(recall)}


def main():
    data = ROOT / "data/datasets/raw/rag/beir_scifact/files/scifact"
    corpus = [json.loads(line) for line in (data / "corpus.jsonl").open(encoding="utf8")]
    queries = {row["_id"]: row["text"] for row in (json.loads(line) for line in (data / "queries.jsonl").open(encoding="utf8"))}
    ids = [row["_id"] for row in corpus]
    documents = [row.get("title", "") + ". " + row["text"] for row in corpus]
    embedder = SentenceTransformer(str(ROOT / "data/models/originality/all-MiniLM-L6-v2"), device="cuda")
    vectors = embedder.encode(documents, batch_size=64, normalize_embeddings=True, show_progress_bar=True)
    query_ids = sorted(queries)
    query_vectors = embedder.encode([queries[key] for key in query_ids], batch_size=64, normalize_embeddings=True)
    lexical = TfidfVectorizer(ngram_range=(1, 2), stop_words="english", sublinear_tf=True, max_features=100000)
    lexical_vectors = lexical.fit_transform(documents)
    query_lexical = lexical.transform([queries[key] for key in query_ids])
    dense_scores = query_vectors @ vectors.T
    lexical_scores = (query_lexical @ lexical_vectors.T).toarray()
    dense = {key: [ids[index] for index in np.argsort(-dense_scores[i])[:50]] for i,key in enumerate(query_ids)}
    sparse = {key: [ids[index] for index in np.argsort(-lexical_scores[i])[:50]] for i,key in enumerate(query_ids)}
    def truth(split):
        frame = pd.read_csv(data / f"qrels/{split}.tsv", sep="\t", dtype={"query-id": str, "corpus-id": str})
        return {str(key): set(group["corpus-id"]) for key,group in frame[frame.score > 0].groupby("query-id")}
    train, test = truth("train"), truth("test")
    assert not set(train) & set(test)
    candidates = {}
    rankings = {}
    for constant in (20, 60, 100):
        rankings[constant] = {key: reciprocal_rank_fusion([dense[key], sparse[key]], constant) for key in queries}
        candidates[constant] = retrieval_metrics(rankings[constant], train)
    best = max(candidates, key=lambda c: candidates[c]["ndcg_at_10"])
    out = ROOT / "data/evaluations/retrieval-quality-20261013.json"
    # Selection is fixed using train qrels before inspecting test labels.
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "benchmark": "BEIR SciFact",
              "selection": {"split": "train qrels", "constant": best, "trials": candidates},
              "test": {"dense": retrieval_metrics(dense, test), "lexical": retrieval_metrics(sparse, test),
                       "hybrid": retrieval_metrics(rankings[best], test)},
              "corpus": len(ids), "limitations": "Science-claim retrieval is not a university tutor relevance survey or independent answer factuality evaluation."}
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
