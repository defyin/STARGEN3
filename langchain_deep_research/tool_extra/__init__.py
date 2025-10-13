"""Forward Semantic academic search tool integration."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Iterable, Optional, Tuple, Sequence

import httpx
from httpx import HTTPError, HTTPStatusError
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field

from open_deep_research.configuration import Configuration


_LOGGER = logging.getLogger(__name__)


class ForwardSemanticInput(BaseModel):
    """LangChain tool schema for forward semantic academic search."""

    query: str = Field(..., description="Forward Semantic search query")
    top_k: int = Field(10, ge=1, le=300, description="Maximum number of papers to return")

    class Config:
        extra = "forbid"


class ForwardSemanticTool(BaseTool):
    """Async integration with the Forward Semantic literature search API."""

    name: str = "forward_semantic_search"
    description: str = (
        "Search peer-reviewed literature via Forward Semantic. Returns richly formatted "
        "results including titles, abstracts, authors, venues, DOIs, and open-access links."
    )
    args_schema: type[BaseModel] = ForwardSemanticInput

    def __init__(self, config: Configuration | None, **kwargs: Any) -> None:  # type: ignore[override]
        super().__init__(**kwargs)
        object.__setattr__(self, "_config", config)
        object.__setattr__(self, "_base_url", (config.forward_semantic_base_url if config else "").rstrip("/"))
        object.__setattr__(self, "_api_key", (config.forward_semantic_api_key if config else None) or "")
        object.__setattr__(self, "_max_results", max(1, int(config.forward_semantic_max_results)) if config else 50)
        object.__setattr__(self, "_rate_limit", max(0.0, float(config.forward_semantic_rate_limit_seconds)) if config else 0.0)
        object.__setattr__(self, "_fields", (config.forward_semantic_fields if config else None) or "title,authors,year,abstract,citationCount,venue,openAccessPdf")
        object.__setattr__(self, "_recommendations_enabled", bool(config.forward_semantic_recommendations_enabled) if config else False)
        object.__setattr__(self, "_recommendation_limit", max(1, int(config.forward_semantic_recommendation_limit)) if config else 10)
        endpoint = (config.forward_semantic_endpoint_path or "") if config else ""
        endpoint = endpoint.strip()
        if endpoint and not endpoint.startswith("/"):
            endpoint = f"/{endpoint}"
        object.__setattr__(self, "_endpoint_path", endpoint)
        method = (config.forward_semantic_http_method if config else "POST") or "POST"
        object.__setattr__(self, "_http_method", method.upper())

    # ------------------------------------------------------------------
    # LangChain tool entrypoints
    # ------------------------------------------------------------------
    def _run(self, *args: Any, **kwargs: Any) -> str:  # pragma: no cover - sync execution unsupported
        raise RuntimeError("Use asynchronous execution with ForwardSemanticTool")

    async def _arun(self, query: str, top_k: int = 10) -> str:
        try:
            papers = await self.search(query=query, max_results=top_k)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.exception("Forward Semantic tool invocation failed", exc_info=exc)
            return f"❌ Forward Semantic search failed for '{query}'. Error: {exc}"

        if not papers:
            return (
                f"No Forward Semantic results found for query '{query}'. "
                "Consider broadening the scope or adjusting filters."
            )

        return self._format_tool_output(query, papers)

    # ------------------------------------------------------------------
    # Public API consumed by the academic pipeline
    # ------------------------------------------------------------------
    async def search(
        self,
        *,
        query: str,
        max_results: Optional[int] = None,
        year: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        """Fetch academic papers from the Forward Semantic API."""

        if not query.strip():
            return []

        if not self._base_url or not self._api_key:
            _LOGGER.warning(
                "Forward Semantic search requested but base URL or API key missing. Returning empty result set.",
            )
            return []

        limit = self._clamp_results(max_results)

        if self._rate_limit:
            await asyncio.sleep(self._rate_limit)

        payload: dict[str, Any] = {
            "query": query,
            "limit": limit,
            "fields": self._fields,
        }
        if year:
            parsed_year = self._parse_year(year)
            if parsed_year is not None:
                payload["year"] = parsed_year
        if self._recommendations_enabled:
            payload["include_recommendations"] = True
            payload["recommendation_limit"] = self._recommendation_limit

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
        }
        if self._http_method == "POST":
            headers["Content-Type"] = "application/json"

        last_error: Optional[str] = None

        candidate_paths = self._candidate_paths()

        methods = self._http_methods_to_try()

        async with httpx.AsyncClient(timeout=30.0) as client:
            for suffix in candidate_paths:
                endpoint = f"{self._base_url}{suffix}"
                for method in methods:
                    attempt = 0
                    while attempt < 3:
                        attempt += 1
                        try:
                            response = await self._dispatch_request(
                                client,
                                method,
                                endpoint,
                                payload,
                                headers,
                            )
                            response.raise_for_status()
                        except HTTPStatusError as exc:  # pragma: no cover - network failure path
                            status = exc.response.status_code
                            text = exc.response.text[:200]
                            last_error = f"{status}: {text}"
                            if status == 429 and attempt < 3:
                                await asyncio.sleep(max(self._rate_limit, 1.0))
                                continue
                            if status in {404, 405}:
                                break
                            raise RuntimeError(
                                f"Forward Semantic API rejected request with status {status}: {exc.response.text}"
                            ) from exc
                        except HTTPError as exc:  # pragma: no cover - network failure path
                            last_error = str(exc)
                            break
                        else:
                            data = response.json()
                            items = self._extract_items(data)
                            return [self._normalize_item(item) for item in items]
                    if last_error and "429" in last_error:
                        break  # do not try alternate methods if rate limited

        if last_error:
            raise RuntimeError(
                "Forward Semantic API endpoint could not be resolved. "
                "Tried paths: "
                + ", ".join(candidate_paths)
                + f". Last error: {last_error}"
            )
        raise RuntimeError("Forward Semantic API endpoint could not be resolved.")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _clamp_results(self, requested: Optional[int]) -> int:
        if requested is None:
            requested = self._max_results
        return max(1, min(int(requested), self._max_results))

    def _parse_year(self, value: Any) -> Optional[int]:
        if value is None:
            return None
        if isinstance(value, int):
            return value
        text = str(value).strip()
        if not text:
            return None
        digits = ""
        for char in text:
            if char.isdigit():
                digits += char
            else:
                break
        if len(digits) == 4:
            try:
                return int(digits)
            except ValueError:
                return None
        try:
            return int(text)
        except ValueError:
            _LOGGER.debug("Unable to parse year value '%s'; skipping year filter.", value)
            return None

    async def _dispatch_request(
        self,
        client: httpx.AsyncClient,
        method: str,
        endpoint: str,
        payload: dict[str, Any],
        headers: dict[str, str],
    ) -> httpx.Response:
        if method == "GET":
            return await client.get(endpoint, params=payload, headers=headers)
        return await client.post(endpoint, json=payload, headers=headers)

    def _extract_items(self, data: Any) -> list[dict[str, Any]]:
        if isinstance(data, dict):
            for key in ("data", "results", "papers", "items"):
                value = data.get(key)
                if isinstance(value, list):
                    return [item for item in value if isinstance(item, dict)]
                if isinstance(value, dict):
                    nested = value.get("items") or value.get("data")
                    if isinstance(nested, list):
                        return [item for item in nested if isinstance(item, dict)]
        elif isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        return []

    def _candidate_paths(self) -> Tuple[str, ...]:
        defaults = (
            "/forward/semantic/search",
            "/forward_semantic/search",
            "/semantic/search",
            "/academic/search",
        )
        if self._endpoint_path:
            if self._endpoint_path in defaults:
                return defaults
            return (self._endpoint_path,) + defaults
        return defaults

    def _http_methods_to_try(self) -> Sequence[str]:
        base_method = self._http_method if self._http_method in {"GET", "POST"} else "POST"
        if base_method == "GET":
            return ("GET", "POST")
        return ("POST", "GET")

    def _normalize_item(self, item: dict[str, Any]) -> dict[str, Any]:
        authors = self._ensure_authors(item.get("authors"))
        open_access_pdf = item.get("openAccessPdf")
        if isinstance(open_access_pdf, dict):
            open_access_pdf = {"url": open_access_pdf.get("url")}
        elif open_access_pdf is None:
            open_access_pdf = {}

        normalized = {
            "title": item.get("title") or "Untitled Paper",
            "abstract": item.get("abstract") or "",
            "year": item.get("year"),
            "venue": item.get("venue") or item.get("publicationVenue"),
            "url": item.get("url") or item.get("primaryUrl"),
            "paperId": item.get("paperId") or item.get("id"),
            "doi": item.get("doi") or item.get("doiLink"),
            "citation_count": item.get("citationCount") or item.get("citations"),
            "authors": authors,
            "score": item.get("score") or item.get("relevanceScore"),
            "openAccessPdf": open_access_pdf,
        }

        # Preserve raw payload for downstream consumers that expect vendor-specific fields
        normalized["_raw"] = item
        return normalized

    def _ensure_authors(self, raw: Any) -> list[str]:
        if isinstance(raw, list):
            result: list[str] = []
            for author in raw:
                if isinstance(author, dict):
                    name = author.get("name") or author.get("fullName")
                    if name:
                        result.append(str(name))
                elif isinstance(author, str):
                    name = author.strip()
                    if name:
                        result.append(name)
            return result
        if isinstance(raw, str):
            return [name.strip() for name in raw.split(",") if name.strip()]
        return []

    def _format_tool_output(self, query: str, papers: Iterable[dict[str, Any]]) -> str:
        lines = [f"Forward Semantic search results for: {query}", ""]
        for idx, paper in enumerate(papers, start=1):
            title = paper.get("title") or "Untitled Paper"
            lines.append(f"--- SOURCE {idx}: {title} ---")
            url = paper.get("url")
            if url:
                lines.append(f"URL: {url}")
            year = paper.get("year")
            if year:
                lines.append(f"YEAR: {year}")
            venue = paper.get("venue")
            if venue:
                lines.append(f"VENUE: {venue}")
            citation = paper.get("citation_count")
            if citation is not None:
                lines.append(f"CITATIONS: {citation}")
            authors = paper.get("authors") or []
            if authors:
                lines.append("AUTHORS: " + ", ".join(authors))
            abstract = (paper.get("abstract") or "").strip()
            if abstract:
                lines.append("ABSTRACT:")
                lines.append(abstract)
            lines.append("-" * 80)
        return "\n".join(lines)


def create_forward_semantic_tool(config: Configuration | None) -> BaseTool:
    """Factory returning a Forward Semantic tool instance."""

    return ForwardSemanticTool(config)


__all__ = ["create_forward_semantic_tool", "ForwardSemanticTool", "ForwardSemanticInput"]
