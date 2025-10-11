"""Semantic Scholar academic search tool integration."""

from __future__ import annotations

import asyncio
from typing import Any, Optional

import httpx
from httpx import HTTPStatusError
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field

from open_deep_research.configuration import Configuration


SEMANTIC_SCHOLAR_API_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
DEFAULT_FIELDS = "title,abstract,url,year,venue,authors"
USER_AGENT_TEMPLATE = "open-deep-research/1.0 (+{contact})"


class SemanticScholarSearchInput(BaseModel):
    """Input schema for Semantic Scholar search tool."""

    query: str = Field(..., description="Semantic Scholar query string.")
    max_results: int = Field(
        default=5,
        ge=1,
        le=50,
        description="Maximum number of papers to return.",
    )

    class Config:
        extra = "forbid"


class SemanticScholarSearchTool(BaseTool):
    """Search academic papers via Semantic Scholar Graph API."""

    name: str = "semantic_scholar_search"
    description: str = (
        "Searches Semantic Scholar for peer-reviewed publications across domains. "
        "Returns titles, abstracts, authors, publication venues, and canonical URLs for citation."
    )
    args_schema: type[BaseModel] = SemanticScholarSearchInput

    def __init__(self, config: Configuration, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        object.__setattr__(self, "_api_key", config.semantic_scholar_api_key or "")
        object.__setattr__(self, "_contact_email", config.semantic_scholar_contact_email or "research.agent@example.com")
        object.__setattr__(self, "_default_max_results", max(1, int(config.semantic_scholar_max_results)))
        object.__setattr__(self, "_max_results_cap", max(1, int(config.semantic_scholar_max_results_cap)))
        object.__setattr__(self, "_rate_limit_delay", max(0.0, float(config.semantic_scholar_rate_limit_seconds)))
        object.__setattr__(self, "_fields", config.semantic_scholar_fields or DEFAULT_FIELDS)

    def _run(self, *args: Any, **kwargs: Any) -> str:  # pragma: no cover
        raise RuntimeError("Use asynchronous execution with SemanticScholarSearchTool")

    async def _arun(self, query: str, max_results: int = 5) -> str:
        effective_limit = self._clamp_results(max_results)
        if self._rate_limit_delay:
            await asyncio.sleep(self._rate_limit_delay)

        headers = {
            "User-Agent": USER_AGENT_TEMPLATE.format(contact=self._contact_email),
            "Accept": "application/json",
        }
        if self._api_key:
            headers["x-api-key"] = self._api_key

        params = {
            "query": query,
            "limit": effective_limit,
            "fields": self._fields,
        }

        try:
            papers = await self._fetch_papers(params, headers)
        except Exception as exc:
            return f"❌ Semantic Scholar search failed for '{query}'. Error: {exc}"

        if not papers:
            return (
                f"No Semantic Scholar papers found for query '{query}'. "
                "Try different keywords or broaden the scope."
            )

        return self._format_results(query, papers)

    def _clamp_results(self, requested: Optional[int]) -> int:
        if requested is None:
            requested = self._default_max_results
        requested = max(1, int(requested))
        return min(requested, self._max_results_cap)

    async def _fetch_papers(self, base_params: dict[str, Any], headers: dict[str, str]) -> list[dict[str, Any]]:
        total_requested = base_params["limit"]
        collected: list[dict[str, Any]] = []
        offset = 0

        async with httpx.AsyncClient(timeout=30.0) as client:
            while len(collected) < total_requested:
                batch_limit = min(100, total_requested - len(collected))
                params = dict(base_params)
                params["limit"] = batch_limit
                params["offset"] = offset

                for attempt in range(3):
                    try:
                        response = await client.get(SEMANTIC_SCHOLAR_API_URL, params=params, headers=headers)
                        response.raise_for_status()
                        break
                    except HTTPStatusError as exc:
                        if exc.response.status_code == 429 and attempt < 2:
                            backoff = max(self._rate_limit_delay, 2.0 * (attempt + 1))
                            await asyncio.sleep(backoff)
                            continue
                        raise RuntimeError("Semantic Scholar API rate limit exceeded. Configure semantic_scholar_api_key or increase semantic_scholar_rate_limit_seconds.") from exc

                data = response.json()
                batch = data.get("data") or []
                collected.extend(batch)

                if len(batch) < batch_limit:
                    break

                offset += batch_limit
                if self._rate_limit_delay:
                    await asyncio.sleep(self._rate_limit_delay)

        return collected[:total_requested]

    def _format_results(self, query: str, papers: list[dict[str, Any]]) -> str:
        buffer: list[str] = [f"Semantic Scholar search results for: {query}\n"]
        for idx, paper in enumerate(papers, start=1):
            title = paper.get("title") or "Untitled Semantic Scholar Paper"
            url = paper.get("url") or ""
            abstract = (paper.get("abstract") or "").strip()
            year = paper.get("year")
            venue = paper.get("venue") or ""
            authors = ", ".join(author.get("name", "") for author in paper.get("authors", []) if author.get("name"))

            buffer.append(f"--- SOURCE {idx}: {title} ---")
            if url:
                buffer.append(f"URL: {url}")
            if year:
                buffer.append(f"YEAR: {year}")
            if venue:
                buffer.append(f"VENUE: {venue}")
            if authors:
                buffer.append(f"AUTHORS: {authors}")
            if abstract:
                buffer.append("ABSTRACT:")
                buffer.append(abstract)
            else:
                buffer.append("ABSTRACT: Not available")
            buffer.append("-" * 80)

        return "\n".join(buffer)


def create_semantic_scholar_search_tool(config: Configuration) -> SemanticScholarSearchTool:
    """Factory to create Semantic Scholar search tool with runtime configuration."""

    return SemanticScholarSearchTool(config=config)


__all__ = ["create_semantic_scholar_search_tool", "SemanticScholarSearchTool", "SemanticScholarSearchInput"]
