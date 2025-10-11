import sys
import types
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from application.retriever.reranker import RerankerConfig, RerankerService


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class _RecordingClient:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = []

    def post(self, url, json, timeout):
        self.calls.append((url, json, timeout))
        if self.error:
            raise self.error
        return _FakeResponse(self.payload)


def test_reranker_http_orders_candidates():
    payload = {"results": [{"chunk_id": "b", "score": 2.0}, {"chunk_id": "a", "score": 1.0}]}
    client = _RecordingClient(payload=payload)
    config = RerankerConfig(enabled=True, endpoint="http://reranker", timeout=1.0, max_candidates=5)
    reranker = RerankerService(config=config, client=client)

    candidates = [
        {"chunk_id": "a", "text": "Alpha summary", "hybrid_score": 0.4},
        {"chunk_id": "b", "text": "Beta outline", "hybrid_score": 0.6},
    ]

    ranked = reranker.rerank("beta", candidates)

    assert client.calls, "Expected HTTP call to reranker"
    assert ranked[0]["chunk_id"] == "b"
    assert ranked[0]["rerank_score"] == pytest.approx(2.0)
    assert ranked[1]["rerank_score"] == pytest.approx(1.0)


def test_reranker_fallback_when_http_fails():
    client = _RecordingClient(error=RuntimeError("offline"))
    config = RerankerConfig(enabled=True, endpoint="http://reranker", timeout=1.0, max_candidates=5)
    reranker = RerankerService(config=config, client=client)

    candidates = [
        {"chunk_id": "x", "text": "legal obligations and duties"},
        {"chunk_id": "y", "text": "engineering specification"},
    ]

    ranked = reranker.rerank("legal duties", candidates)

    assert ranked[0]["chunk_id"] == "x"
    assert ranked[0]["rerank_score"] >= ranked[1]["rerank_score"]


def test_reranker_disabled_returns_input():
    config = RerankerConfig(enabled=False, endpoint=None, timeout=1.0, max_candidates=2)
    reranker = RerankerService(config=config)
    items = [{"chunk_id": "c1"}, {"chunk_id": "c2"}]

    ranked = reranker.rerank("query", items)

    assert ranked is items
