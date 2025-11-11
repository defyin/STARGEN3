#!/usr/bin/env python3
"""Offline recall evaluation for DocsGPT vectorstores."""

import argparse
import json
import os
import statistics
from dataclasses import dataclass
from typing import List, Optional

from bson.objectid import ObjectId

from application.core.mongo_db import MongoDB
from application.core.settings import settings
from application.vectorstore.faiss import FaissStore

try:
    from application.retriever.classic_rag import _merge_and_select
except ImportError:  # pragma: no cover - defensive
    raise RuntimeError("Hybrid merge helper not found; ensure application path is on sys.path")

DEFAULT_TOP_K = int(os.getenv("RECALL_EVAL_TOP_K", "8"))


@dataclass
class RecallQuery:
    source_id: str
    query: str
    expected: List[str]
    top_k: int = DEFAULT_TOP_K


def load_queries(path: str) -> List[RecallQuery]:
    with open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    queries: List[RecallQuery] = []
    for item in raw:
        queries.append(
            RecallQuery(
                source_id=item["source_id"],
                query=item["query"],
                expected=item.get("expected", []),
                top_k=item.get("top_k", DEFAULT_TOP_K),
            )
        )
    return queries


def evaluate_query(store: FaissStore, query: RecallQuery) -> dict:
    dense_results = store.docsearch.similarity_search_with_relevance_scores(
        query.query, k=query.top_k
    )
    dense_map = {}
    for doc, score in dense_results:
        metadata = doc.metadata or {}
        chunk_id = metadata.get("chunk_id") or metadata.get("doc_id") or str(hash(doc.page_content))
        dense_map[chunk_id] = {
            "title": metadata.get("title"),
            "text": doc.page_content,
            "source": metadata.get("source"),
            "metadata": metadata,
            "chunk_id": chunk_id,
            "similarity": float(score) if score is not None else None,
            "bm25": None,
            "hybrid_score": float(score) if score is not None else None,
        }

    try:
        bm25_candidates = store.bm25_search(query.query, k=query.top_k * 2)
    except Exception:  # pragma: no cover - defensive
        bm25_candidates = []

    merged = _merge_and_select(dense_map, bm25_candidates, query.source_id, query.top_k)

    hit = False
    hit_rank: Optional[int] = None
    for idx, entry in enumerate(merged, start=1):
        text_lower = entry["text"].lower()
        if any(term.lower() in text_lower for term in query.expected):
            hit = True
            hit_rank = idx
            break

    return {
        "query": query.query,
        "expected": query.expected,
        "hit": hit,
        "hit_rank": hit_rank,
        "results": [entry["text"][:160] for entry in merged],
    }


def main():
    parser = argparse.ArgumentParser(description="Evaluate recall@K on stored vector indexes")
    parser.add_argument("dataset", help="JSON file with evaluation queries")
    parser.add_argument("--mongo", help="Mongo connection string", default=settings.MONGO_URI)
    args = parser.parse_args()

    queries = load_queries(args.dataset)
    if not queries:
        raise SystemExit("No queries loaded")

    client = MongoDB.get_client()
    db = client[settings.MONGO_DB_NAME]
    sources_collection = db["sources"]

    results = []
    for item in queries:
        if not ObjectId.is_valid(item.source_id):
            logger.warning("[SKIP] invalid source id: %s", item.source_id)
            continue
        doc = sources_collection.find_one({"_id": ObjectId(item.source_id)})
        if not doc:
            logger.warning("[SKIP] source not found: %s", item.source_id)
            continue

        store = FaissStore(item.source_id, settings.EMBEDDINGS_KEY)
        res = evaluate_query(store, item)
        results.append(res)
        status = "HIT" if res["hit"] else "MISS"
        rank_info = f"rank={res['hit_rank']}" if res["hit_rank"] else "rank=NA"
        logger.info("[%s] %s (%s)", status, res["query"], rank_info)

    if results:
        hit_ranks = [r["hit_rank"] for r in results if r["hit_rank"]]
        hit_ratio = sum(1 for r in results if r["hit"]) / len(results)
        mean_rank = statistics.mean(hit_ranks) if hit_ranks else None
        logger.info("--- Summary ---")
        logger.info("Queries: %d", len(results))
        logger.info("Recall@%d: %.2f%%", DEFAULT_TOP_K, hit_ratio * 100)
        if mean_rank:
            logger.info("Mean Hit Rank: %.2f", mean_rank)


if __name__ == "__main__":
    main()
