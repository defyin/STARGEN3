import sys
from pathlib import Path

import httpx
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from open_deep_research.configuration import Configuration, EmbeddingProvider
from semantic_scholar_tool import SemanticScholarSearchTool


def _make_config(**overrides):
    base = dict(
        rag_enabled=True,
        rag_embedding_provider=EmbeddingProvider.OPENAI,
        semantic_scholar_api_key="unit-test-key",
        semantic_scholar_contact_email="unit@test.local",
        semantic_scholar_max_results=5,
        semantic_scholar_max_results_cap=8,
        semantic_scholar_rate_limit_seconds=0.0,
    )
    base.update(overrides)
    return Configuration(**base)


def test_semantic_scholar_clamp_respects_cap():
    tool = SemanticScholarSearchTool(_make_config())
    assert tool._clamp_results(3) == 3
    assert tool._clamp_results(50) == 8


@pytest.mark.asyncio
async def test_semantic_scholar_fetch_builds_request(monkeypatch):
    tool = SemanticScholarSearchTool(_make_config())

    calls: list[dict] = []

    class DummyResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [{"title": "Test Paper", "authors": [{"name": "Author"}]}]}

    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url, params=None, headers=None):
            calls.append({"url": url, "params": params, "headers": headers})
            return DummyResponse()

    monkeypatch.setattr(httpx, "AsyncClient", DummyClient)

    output = await tool._arun("test query", max_results=3)

    assert "Test Paper" in output
    assert calls, "Expected at least one HTTP call"
    call = calls[0]
    assert call["url"] == "https://api.semanticscholar.org/graph/v1/paper/search"
    assert call["params"]["limit"] == 3
    assert call["params"]["offset"] == 0
    assert call["headers"]["x-api-key"] == "unit-test-key"
