"""Utilities for reranking retrieved chunks using a local BGE reranker service."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional

import httpx

logger = logging.getLogger(__name__)


@dataclass
class RerankerConfig:
    enabled: bool
    endpoint: Optional[str]
    timeout: float
    max_candidates: int

    @classmethod
    def from_env(cls) -> "RerankerConfig":
        enabled = os.getenv("ENABLE_RERANKER", "false").lower() == "true"
        endpoint = os.getenv("BGE_RERANKER_ENDPOINT") or os.getenv("RERANKER_ENDPOINT")
        timeout = float(os.getenv("BGE_RERANKER_TIMEOUT", "2.0"))
        max_candidates = int(os.getenv("BGE_RERANKER_MAX_CANDIDATES", "40"))
        return cls(enabled=enabled, endpoint=endpoint, timeout=timeout, max_candidates=max_candidates)


class _OverlapFallbackReranker:
    """Lightweight lexical similarity reranker for fallback scenarios."""

    def __init__(self) -> None:
        self._tokenizer = None

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        return [token for token in text.replace("\n", " ").split(" ") if token]

    def rerank(self, query: str, candidates: List[Dict]) -> List[Dict]:
        query_tokens = set(self._tokenize(query)) or set(query)
        scored: List[Dict] = []
        for item in candidates:
            text = item.get("text") or ""
            tokens = self._tokenize(text)
            if not tokens:
                score = 0.0
            else:
                overlap = len(query_tokens.intersection(tokens))
                score = overlap / len(tokens)
            item["rerank_score"] = score
            scored.append(item)
        scored.sort(key=lambda doc: (doc.get("rerank_score", 0.0), doc.get("hybrid_score", 0.0)), reverse=True)
        return scored


class RerankerService:
    """HTTP-based reranker with lexical fallback for resilience."""

    def __init__(
        self,
        config: Optional[RerankerConfig] = None,
        client: Optional[httpx.Client] = None,
    ) -> None:
        self.config = config or RerankerConfig.from_env()
        self._client = client
        self._fallback = _OverlapFallbackReranker()

    def _prepare_payload(self, query: str, candidates: Iterable[Dict]) -> Dict:
        payload = {
            "query": query,
            "passages": [],
        }
        for item in candidates:
            payload["passages"].append(
                {
                    "chunk_id": item.get("chunk_id"),
                    "text": item.get("text", ""),
                    "metadata": item.get("metadata", {}),
                }
            )
        return payload

    @staticmethod
    def _parse_scores(response_json: Dict) -> Dict[str, float]:
        scores: Dict[str, float] = {}
        payload = response_json.get("results") if isinstance(response_json, dict) else response_json
        if not isinstance(payload, list):
            return scores
        for item in payload:
            if not isinstance(item, dict):
                continue
            chunk_id = item.get("chunk_id") or item.get("id")
            score = item.get("score")
            if chunk_id is None or score is None:
                continue
            try:
                scores[str(chunk_id)] = float(score)
            except (TypeError, ValueError):  # pragma: no cover - defensive
                continue
        return scores

    def _http_rerank(self, query: str, candidates: List[Dict]) -> Optional[List[Dict]]:
        if not self.config.endpoint or not candidates:
            return None

        limited_candidates = candidates[: self.config.max_candidates or len(candidates)]
        payload = self._prepare_payload(query, limited_candidates)
        try:
            if self._client:
                response = self._client.post(self.config.endpoint, json=payload, timeout=self.config.timeout)
            else:
                response = httpx.post(self.config.endpoint, json=payload, timeout=self.config.timeout)
            response.raise_for_status()
            scores = self._parse_scores(response.json())
        except Exception as exc:  # pragma: no cover - network failures best-effort
            logger.warning("Reranker HTTP call failed: %s", exc)
            return None

        if not scores:
            logger.warning("Reranker responded without scores; falling back")
            return None

        for candidate in candidates:
            chunk_id = candidate.get("chunk_id")
            if chunk_id in scores:
                candidate["rerank_score"] = scores[chunk_id]

        candidates.sort(
            key=lambda doc: (
                doc.get("rerank_score", float("-inf")),
                doc.get("hybrid_score", doc.get("similarity", 0.0)),
            ),
            reverse=True,
        )
        return candidates

    def rerank(self, query: str, candidates: List[Dict]) -> List[Dict]:
        if not self.config.enabled or len(candidates) <= 1:
            return candidates

        ordered = self._http_rerank(query, candidates)
        if ordered is not None:
            return ordered

        return self._fallback.rerank(query, candidates)


__all__ = ["RerankerService", "RerankerConfig"]
