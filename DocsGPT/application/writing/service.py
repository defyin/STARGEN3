"""Writing services bridging to the embedded LangGraph research agents."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Optional

from application.core.mongo_db import MongoDB
from application.core.settings import settings
from application.writing import deep_research
from open_deep_research.session_runner import ClarificationMissingError, ResearchRunResult

DEFAULT_WRITING_CONFIG: Dict[str, Any] = {
    "graph_endpoint": "",
    "graph_id": "",
    "api_key": "",
    "model": "",
    "temperature": 0.7,
    "system_prompt": "",
    "metadata": {},
    "opening_message": "您好！请告诉我想要研究的主题，我们即可开始深入分析。",
}


@dataclass(frozen=True)
class WritingRunContext:
    """Resolved execution inputs for a writing request."""

    agent_id: Optional[str]
    merged_config: Dict[str, Any]
    runtime_overrides: Dict[str, Any]
    clarification_responses: Optional[Iterable[str]]

    @property
    def has_agent(self) -> bool:
        return bool(self.agent_id)


class WritingConfigService:
    """Persistence helper for writing configuration."""

    def __init__(self) -> None:
        mongo = MongoDB.get_client()
        db = mongo[settings.MONGO_DB_NAME]
        self.collection = db["writing_configs"]

    def get_global_config(self) -> Dict[str, Any]:
        document = self.collection.find_one({"_id": "global"})
        stored = document.get("config", {}) if document else {}
        merged = DEFAULT_WRITING_CONFIG.copy()
        merged.update(stored)
        return merged

    def upsert_global_config(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Update global config, merging with defaults."""
        merged = DEFAULT_WRITING_CONFIG.copy()
        merged.update(payload or {})
        self.collection.update_one(
            {"_id": "global"},
            {"$set": {"config": merged}},
            upsert=True,
        )
        return merged


class WritingService:
    """High-level entry point for writing conversations."""

    def __init__(self, config_service: Optional[WritingConfigService] = None) -> None:
        self.config_service = config_service or WritingConfigService()
        self._logger = logging.getLogger(__name__)

    def list_agents(self) -> list[Dict[str, Any]]:
        """Return available deep research agents with metadata."""

        try:
            agents = deep_research.list_agents()
        except Exception as exc:  # pragma: no cover - defensive guard
            self._logger.exception("Failed to list writing agents", exc_info=exc)
            return []
        return [agent.to_dict() for agent in agents]

    def prepare_run(
        self,
        agent_id: Optional[str],
        overrides: Optional[Dict[str, Any]] = None,
    ) -> WritingRunContext:
        """Return execution context for a writing run."""

        return self._resolve_execution_context(agent_id, overrides or {})

    def generate(
        self,
        prompt: str,
        *,
        agent_id: Optional[str] = None,
        overrides: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Trigger a research session or return clarification prompts."""

        context = self._resolve_execution_context(agent_id, overrides or {})

        if not context.has_agent:
            return {
                "response": "请选择一个智能体后再开始对话。",
                "thought": "",
                "sources": [],
                "tool_calls": [],
                "config": context.merged_config,
                "requiresClarification": False,
            }

        try:
            result = deep_research.run_session_sync(
                context.agent_id,
                prompt,
                overrides=context.runtime_overrides,
                clarification_responses=context.clarification_responses,
            )
        except ClarificationMissingError as exc:
            return {
                "response": exc.question,
                "thought": "",
                "sources": [],
                "tool_calls": [],
                "config": context.merged_config,
                "requiresClarification": True,
                "clarification": {
                    "question": exc.question,
                    "index": exc.index,
                    "agent_id": context.agent_id,
                },
            }
        except Exception as exc:  # pragma: no cover - defensive guard
            self._logger.exception("Writing agent run failed", exc_info=exc)
            return {
                "response": f"写作智能体运行失败：{exc}",
                "thought": "",
                "sources": [],
                "tool_calls": [],
                "config": context.merged_config,
                "requiresClarification": False,
                "error": str(exc),
            }
        return self.build_success_payload(result, context)

    def _resolve_execution_context(
        self,
        agent_id: Optional[str],
        overrides: Dict[str, Any],
    ) -> WritingRunContext:
        base_config = self.config_service.get_global_config()
        merged_config = base_config.copy()

        agent_from_override = (
            overrides.get("agent_id") if isinstance(overrides, dict) else None
        )
        effective_agent_id = agent_id or agent_from_override

        runtime_overrides = _extract_runtime_overrides(overrides)
        clarification_responses = _extract_clarification_responses(overrides)

        if runtime_overrides:
            merged_config.update(runtime_overrides)

        return WritingRunContext(
            agent_id=effective_agent_id,
            merged_config=merged_config,
            runtime_overrides=runtime_overrides,
            clarification_responses=clarification_responses,
        )

    def build_success_payload(
        self,
        result: ResearchRunResult,
        context: WritingRunContext,
    ) -> Dict[str, Any]:
        metadata = {
            "clarifications": [
                {"question": q, "answer": a} for q, a in result.clarifications
            ],
            "output_path": str(result.output_path) if result.output_path else None,
        }
        progress_log = _extract_progress_log(result.final_state)

        return {
            "response": result.final_report,
            "thought": progress_log,
            "sources": _extract_sources_from_state(result.final_state),
            "tool_calls": [],
            "config": context.merged_config,
            "requiresClarification": False,
            "metadata": metadata,
        }


def _extract_runtime_overrides(payload: Dict[str, Any]) -> Dict[str, Any]:
    config = payload.get("config") if isinstance(payload, dict) else None
    if isinstance(config, dict):
        return dict(config)
    return {}


def _extract_clarification_responses(
    payload: Dict[str, Any],
) -> Optional[Iterable[str]]:
    responses = payload.get("clarification_responses") if isinstance(payload, dict) else None
    if responses is None:
        return None
    if isinstance(responses, (list, tuple)):
        return list(responses)
    return [str(responses)]


def _extract_sources_from_state(state: Dict[str, Any]) -> list[Dict[str, Any]]:
    if not isinstance(state, dict):
        return []
    sources = state.get("sources")
    if isinstance(sources, list):
        return [s for s in sources if isinstance(s, dict)]
    return []


def _extract_progress_log(state: Dict[str, Any]) -> str:
    if not isinstance(state, dict):
        return ""

    notes = state.get("raw_notes") or state.get("notes")
    if isinstance(notes, list):
        formatted = [str(note).strip() for note in notes if str(note).strip()]
        if formatted:
            joined = "\n".join(formatted)
            if len(joined) > 2000:
                return joined[:2000] + "\n..."
            return joined

    messages = state.get("messages")
    if isinstance(messages, list):
        formatted = []
        for message in messages:
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str) and content.strip():
                    formatted.append(content.strip())
        if formatted:
            joined = "\n".join(formatted)
            if len(joined) > 2000:
                return joined[:2000] + "\n..."
            return joined

    return ""


__all__ = [
    "DEFAULT_WRITING_CONFIG",
    "WritingConfigService",
    "WritingService",
]
