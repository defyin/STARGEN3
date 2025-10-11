"""Integration helpers for the embedded Open Deep Research framework."""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from open_deep_research.instances import InstanceRegistry
from open_deep_research.session_runner import (
    ResearchRunResult,
    load_environment,
    run_research_session,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEEP_RESEARCH_ROOT = _REPO_ROOT / "langchain_deep_research"
_INSTANCE_ROOT = _DEEP_RESEARCH_ROOT / "configs" / "instances"
_DEFAULT_DOTENV = _REPO_ROOT / ".env"


@dataclass(frozen=True)
class AgentDescriptor:
    """Serializable summary of a configured research agent."""

    id: str
    name: str
    description: str
    tags: List[str]
    metadata: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@lru_cache(maxsize=1)
def _get_registry() -> InstanceRegistry:
    return InstanceRegistry(root=_INSTANCE_ROOT)


def list_agents() -> List[AgentDescriptor]:
    """Return metadata for all configured research instances."""

    load_environment(_DEFAULT_DOTENV)
    registry = _get_registry()
    descriptors: List[AgentDescriptor] = []
    for agent_id in registry.available():
        spec = registry.get_spec(agent_id)
        descriptors.append(
            AgentDescriptor(
                id=spec.id,
                name=spec.display_name or spec.id,
                description=spec.description or "",
                tags=list(spec.tags or []),
                metadata=dict(spec.metadata or {}),
            )
        )
    return descriptors


def run_session_sync(
    instance_id: str,
    user_prompt: str,
    *,
    overrides: Optional[Mapping[str, Any]] = None,
    clarification_responses: Optional[Iterable[str]] = None,
    output_path: Optional[Path] = None,
    dotenv_path: Optional[Path] = None,
) -> ResearchRunResult:
    """Execute a deep research session synchronously."""

    env_path = dotenv_path or _DEFAULT_DOTENV
    load_environment(env_path, override=False)

    responses = tuple(clarification_responses) if clarification_responses else None

    coroutine = run_research_session(
        instance_id,
        user_prompt,
        overrides=overrides or {},
        clarification_responses=responses,
        output_path=output_path,
        dotenv_path=env_path,
    )
    return _run_asyncio(coroutine)


def _run_asyncio(coro: Any) -> Any:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    if loop.is_running():  # pragma: no cover - safety guard
        raise RuntimeError("Cannot run research session inside an active event loop")

    return loop.run_until_complete(coro)


__all__ = [
    "AgentDescriptor",
    "list_agents",
    "run_session_sync",
]
