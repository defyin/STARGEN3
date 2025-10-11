"""Helper utilities to build reusable deep research instances."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Iterable, Mapping

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from open_deep_research.configuration import Configuration
from open_deep_research.deep_researcher import deep_researcher

ConfigDict = dict[str, Any]
GraphType = Any


def _enum_to_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (list, tuple)):
        converted = [_enum_to_value(v) for v in value]
        return tuple(converted) if isinstance(value, tuple) else converted
    if isinstance(value, dict):
        return {k: _enum_to_value(v) for k, v in value.items()}
    return value


def build_runnable_config(overrides: Mapping[str, Any]) -> RunnableConfig:
    base = _enum_to_value(Configuration().model_dump())
    merged = {**base, **dict(overrides)}
    return RunnableConfig(configurable=merged)


@dataclass(slots=True)
class ResearchInstance:
    """Reusable configuration + prompting bundle."""

    name: str
    system_instruction: str
    sections: Iterable[str]
    config_overrides: Mapping[str, Any] = field(default_factory=dict)
    post_instruction: str | None = None
    ensure_clarification: bool = True
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def build_initial_prompt(self, query: str) -> str:
        section_block = "\n".join(f"- {section}" for section in self.sections)
        parts = [self.system_instruction.strip(), "# 用户问题", query.strip(), "# 目标章节", section_block]
        if self.post_instruction:
            parts.append(self.post_instruction.strip())
        return "\n\n".join(parts)

    def build_initial_state(self, query: str) -> dict[str, Any]:
        prompt = self.build_initial_prompt(query)
        return {
            "messages": [HumanMessage(content=prompt)],
            "supervisor_messages": [],
            "research_brief": None,
            "raw_notes": [],
            "notes": [],
            "final_report": "",
        }

    def build_config(self) -> RunnableConfig:
        overrides = dict(self.config_overrides)
        if self.ensure_clarification and "allow_clarification" not in overrides:
            overrides["allow_clarification"] = True
        return build_runnable_config(overrides)

    async def run(
        self,
        query: str,
        *,
        graph: GraphType | None = None,
        runnable_config: RunnableConfig | None = None,
    ) -> dict[str, Any]:
        graph = graph or deep_researcher
        config = runnable_config or self.build_config()
        state = self.build_initial_state(query)
        return await graph.ainvoke(state, config)

    def create_fastapi_handler(
        self,
        *,
        graph: GraphType | None = None,
    ) -> Callable[[Mapping[str, Any]], Awaitable[Mapping[str, Any]]]:
        async def handler(payload: Mapping[str, Any]) -> Mapping[str, Any]:
            query = str(payload.get("query", "")).strip()
            if not query:
                return {"error": "query is required"}
            result = await self.run(query, graph=graph)
            return {"final_report": result.get("final_report", ""), "state": result}

        return handler

    def create_flask_handler(
        self,
        *,
        graph: GraphType | None = None,
    ) -> Callable[[Mapping[str, Any]], Mapping[str, Any]]:
        async_handler = self.create_fastapi_handler(graph=graph)

        def handler(payload: Mapping[str, Any]) -> Mapping[str, Any]:
            return asyncio.run(async_handler(payload))

        return handler


__all__ = ["ResearchInstance", "build_runnable_config"]
