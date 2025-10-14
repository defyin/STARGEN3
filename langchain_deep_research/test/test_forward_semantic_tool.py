import httpx
import pytest
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from open_deep_research.configuration import Configuration, EmbeddingProvider
from tool_extra import ForwardSemanticTool


def _make_config(**overrides):
    base = dict(
        rag_enabled=True,
        forward_semantic_base_url="https://example.com/api/v1",
        forward_semantic_api_key="test-key",
        forward_semantic_max_results=5,
        forward_semantic_rate_limit_seconds=0.0,
        forward_semantic_fields="title,authors",
        forward_semantic_recommendations_enabled=False,
        forward_semantic_endpoint_path="/custom/search",
        forward_semantic_http_method="GET",
        rag_embedding_provider=EmbeddingProvider.OPENAI,
    )
    base.update(overrides)
    return Configuration(**base)


@pytest.mark.asyncio
async def test_forward_semantic_tool_path_and_method_fallback(monkeypatch):
    config = _make_config()
    tool = ForwardSemanticTool(config)

    calls = []

    async def fake_dispatch(self, client, method, endpoint, payload, headers):
        calls.append((method, endpoint))
        request = httpx.Request(method, endpoint)
        if len(calls) == 1:
            response = httpx.Response(405, text="not allowed", request=request)
            raise httpx.HTTPStatusError("method not allowed", request=request, response=response)
        return httpx.Response(
            200,
            json={"data": [{"title": "Test Paper", "abstract": "", "authors": []}]},
            request=request,
        )

    monkeypatch.setattr(ForwardSemanticTool, "_dispatch_request", fake_dispatch, raising=False)

    results = await tool.search(query="test query", year="2023-", max_results=3)

    assert len(results) == 1
    assert calls[0] == ("GET", "https://example.com/api/v1/custom/search")
    assert calls[1] == ("GET", "https://example.com/api/v1/graph/v1/paper/search")


def test_forward_semantic_tool_parses_year():
    tool = ForwardSemanticTool(_make_config())
    assert tool._parse_year("2023-") == 2023
    assert tool._parse_year("2023") == 2023
    assert tool._parse_year("invalid") is None


def test_candidate_requests_include_fallback():
    tool = ForwardSemanticTool(_make_config(forward_semantic_endpoint_path="/preferred"))
    requests = tool._candidate_requests()
    assert requests[0] == ("GET", "/preferred")
    assert requests[1] == ("GET", "/graph/v1/paper/search")


@pytest.mark.asyncio
async def test_forward_semantic_tool_coerces_non_numeric_limit(monkeypatch):
    config = _make_config()
    tool = ForwardSemanticTool(config)

    recorded_limit = {}

    async def fake_dispatch(self, client, method, endpoint, payload, headers):
        recorded_limit["value"] = payload.get("limit")
        request = httpx.Request(method, endpoint)
        return httpx.Response(200, json={"data": []}, request=request)

    monkeypatch.setattr(ForwardSemanticTool, "_dispatch_request", fake_dispatch, raising=False)

    results = await tool.search(query="test query", max_results="2023-")

    assert results == []
    assert recorded_limit["value"] == tool._max_results
