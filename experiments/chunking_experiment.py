"""Compare ways of chunking customer profiles for retrieval.

Strategies:
  current     - the text rag_system.py indexes today: demographics,
                preferences and age. (It also reads 'interests' and 'income',
                which customers.json does not have, so purchase history and
                segments are never indexed.)
  full        - one chunk per customer with every text field.
  field       - one chunk per field (demographics, preferences, purchase
                history, segments); a customer's score is its best chunk.
  window-N    - the full profile split into N-word windows (stride N/2);
                a customer's score is its best window.

Metrics over the labelled queries in retrieval_queries.json:
  recall@k  - share of a query's relevant customers found in the top k
  MRR       - 1 / rank of the first relevant customer

Usage:
    python chunking_experiment.py                  # TF-IDF (no download)
    python chunking_experiment.py --embedder minilm  # all-MiniLM-L6-v2 via ChromaDB
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Callable

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CUSTOMERS = json.loads((ROOT / "backend/data/customers.json").read_text())["customers"]
QUERIES = json.loads((Path(__file__).parent / "retrieval_queries.json").read_text())["queries"]

Chunk = tuple[str, str]  # (customer_id, text)


def _segments(c: dict) -> str:
    return ", ".join(s.replace("_", " ") for s in c.get("segments", []))


def _full_text(c: dict) -> str:
    return ". ".join(
        [c["demographics"], c["preferences"], c["purchase_history"], _segments(c)]
    )


def chunk_current(c: dict) -> list[str]:
    interests = c.get("interests", [])
    interests = ", ".join(interests) if isinstance(interests, list) else str(interests)
    return [
        f"{c.get('demographics', '')} {c.get('preferences', '')} {interests} "
        f"age {c.get('age', 0)} income {c.get('income', 0)} {c.get('location', '')}"
    ]


def chunk_full(c: dict) -> list[str]:
    return [_full_text(c)]


def chunk_field(c: dict) -> list[str]:
    return [c["demographics"], c["preferences"], c["purchase_history"], _segments(c)]


def chunk_window(size: int) -> Callable[[dict], list[str]]:
    def chunk(c: dict) -> list[str]:
        words = _full_text(c).split()
        step = max(1, size // 2)
        return [
            " ".join(words[i : i + size])
            for i in range(0, max(1, len(words) - step), step)
        ]

    return chunk


STRATEGIES: dict[str, Callable[[dict], list[str]]] = {
    "current": chunk_current,
    "full": chunk_full,
    "field": chunk_field,
    "window-16": chunk_window(16),
    "window-32": chunk_window(32),
}


def tfidf_embedder(texts: list[str]) -> Callable[[list[str]], np.ndarray]:
    from sklearn.feature_extraction.text import TfidfVectorizer

    vec = TfidfVectorizer(stop_words="english", sublinear_tf=True).fit(texts)
    return lambda batch: vec.transform(batch).toarray()


def minilm_embedder(texts: list[str]) -> Callable[[list[str]], np.ndarray]:
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

    ef = DefaultEmbeddingFunction()  # all-MiniLM-L6-v2, ChromaDB's default
    return lambda batch: np.array(ef(batch))


EMBEDDERS = {"tfidf": tfidf_embedder, "minilm": minilm_embedder}


def _normalise(m: np.ndarray) -> np.ndarray:
    return m / np.clip(np.linalg.norm(m, axis=1, keepdims=True), 1e-12, None)


def evaluate(strategy: Callable[[dict], list[str]], embedder_name: str, ks=(3, 5)) -> dict:
    chunks: list[Chunk] = [(c["id"], t) for c in CUSTOMERS for t in strategy(c)]
    embed = EMBEDDERS[embedder_name]([t for _, t in chunks])
    chunk_vecs = _normalise(embed([t for _, t in chunks]))
    query_vecs = _normalise(embed([q["q"] for q in QUERIES]))
    owners = [cid for cid, _ in chunks]

    recalls = {k: [] for k in ks}
    reciprocal_ranks = []
    for qv, q in zip(query_vecs, QUERIES):
        sims = chunk_vecs @ qv
        best: dict[str, float] = {}
        for cid, s in zip(owners, sims):  # customer score = its best chunk
            best[cid] = max(best.get(cid, -1.0), float(s))
        ranking = sorted(best, key=best.get, reverse=True)
        relevant = set(q["relevant"])
        for k in ks:
            recalls[k].append(len(relevant & set(ranking[:k])) / len(relevant))
        first = next(i for i, cid in enumerate(ranking, 1) if cid in relevant)
        reciprocal_ranks.append(1 / first)

    return {
        "chunks": len(chunks),
        **{f"recall@{k}": round(float(np.mean(v)), 3) for k, v in recalls.items()},
        "mrr": round(float(np.mean(reciprocal_ranks)), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--embedder", choices=EMBEDDERS, default="tfidf")
    args = parser.parse_args()

    print(f"Embedder: {args.embedder} | {len(CUSTOMERS)} customers | {len(QUERIES)} queries\n")
    print(f"{'strategy':<11}{'chunks':>7}{'recall@3':>10}{'recall@5':>10}{'MRR':>7}")
    results = {}
    for name, strategy in STRATEGIES.items():
        r = evaluate(strategy, args.embedder)
        results[name] = r
        print(f"{name:<11}{r['chunks']:>7}{r['recall@3']:>10}{r['recall@5']:>10}{r['mrr']:>7}")

    out = Path(__file__).parent / f"results_{args.embedder}.json"
    out.write_text(json.dumps(results, indent=2))
    print(f"\nSaved {out.name}")


if __name__ == "__main__":
    main()
