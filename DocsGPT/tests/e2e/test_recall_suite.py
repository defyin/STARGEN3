from __future__ import annotations

import math
from typing import Sequence

import pytest

DATASET = [
    {
        "query": "法律责任定义",
        "expected": {"law-1", "law-3"},
        "dense": ["law-1", "background-a", "background-b"],
        "hybrid": ["law-1", "law-3", "background-a"],
        "rerank": ["law-3", "law-1", "background-b"],
    },
    {
        "query": "审批流程步骤",
        "expected": {"proc-2"},
        "dense": ["proc-5", "proc-2", "proc-1"],
        "hybrid": ["proc-2", "proc-5", "proc-1"],
        "rerank": ["proc-2", "proc-5", "proc-1"],
    },
    {
        "query": "安全检查频率",
        "expected": {"safety-7", "safety-8"},
        "dense": ["safety-6", "safety-7", "background-c"],
        "hybrid": ["safety-7", "safety-8", "safety-6"],
        "rerank": ["safety-8", "safety-7", "safety-6"],
    },
]


def _recall_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    top_k = set(retrieved[:k])
    hits = len(top_k & relevant)
    return hits / len(relevant) if relevant else 0.0


def _precision_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    top_k = retrieved[:k]
    hits = sum(1 for item in top_k if item in relevant)
    return hits / k if k else 0.0


def _dcg_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    dcg = 0.0
    for idx, item in enumerate(retrieved[:k], start=1):
        if item in relevant:
            dcg += 1.0 / math.log2(idx + 1)
    return dcg


def _ndcg_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    ideal_order = list(relevant)
    ideal_dcg = _dcg_at_k(ideal_order, relevant, min(k, len(relevant)))
    if ideal_dcg == 0:
        return 0.0
    return _dcg_at_k(retrieved, relevant, k) / ideal_dcg


def _evaluate(stage: str, k: int) -> dict[str, float]:
    recall_values = []
    precision_values = []
    ndcg_values = []
    for entry in DATASET:
        retrieved = entry[stage]
        relevant = entry["expected"]
        recall_values.append(_recall_at_k(retrieved, relevant, k))
        precision_values.append(_precision_at_k(retrieved, relevant, k))
        ndcg_values.append(_ndcg_at_k(retrieved, relevant, k))
    count = len(DATASET)
    return {
        "recall@k": sum(recall_values) / count,
        "precision@k": sum(precision_values) / count,
        "ndcg@k": sum(ndcg_values) / count,
    }


@pytest.mark.parametrize("k", [3])
def test_recall_suite_metrics_improve(k):
    dense = _evaluate("dense", k)
    hybrid = _evaluate("hybrid", k)
    rerank = _evaluate("rerank", k)

    assert hybrid["recall@k"] >= dense["recall@k"]
    assert rerank["recall@k"] >= hybrid["recall@k"]
    assert rerank["precision@k"] >= dense["precision@k"]
    assert rerank["ndcg@k"] >= hybrid["ndcg@k"]
