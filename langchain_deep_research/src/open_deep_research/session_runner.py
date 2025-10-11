"""High-level helpers for running deep research sessions based on YAML instances."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional, Sequence
from uuid import uuid4

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig

from Instant.instance_base import ResearchInstance
from open_deep_research.deep_researcher import deep_researcher
from open_deep_research.instances import load_instance

ClarificationResponder = Callable[[str, int], str]


@dataclass(slots=True)
class ResearchRunResult:
    """Container for the output of a research session."""

    final_state: Mapping[str, Any]
    final_report: str
    clarifications: Sequence[tuple[str, str]]
    output_path: Optional[Path]


class ClarificationMissingError(RuntimeError):
    """Raised when the agent requests clarification but no response is available."""

    def __init__(self, question: str, index: int) -> None:
        self.question = question
        self.index = index
        super().__init__(
            f"Clarification required for question #{index + 1}: {question}"
        )


def load_environment(dotenv_path: str | os.PathLike[str] | None = ".env", *, override: bool = False) -> None:
    """Load environment variables from a .env file if present."""

    if dotenv_path is None:
        return
    path_obj = Path(dotenv_path)
    if not path_obj.exists():
        return
    load_dotenv(dotenv_path=str(path_obj), override=override)


def _deep_update(target: dict[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in overrides.items():
        if (
            key in target
            and isinstance(target[key], dict)
            and isinstance(value, Mapping)
        ):
            target[key] = _deep_update(dict(target[key]), value)
        else:
            target[key] = value
    return target


def _prepare_runnable_config(
    instance: ResearchInstance,
    overrides: Mapping[str, Any] | None = None,
    *,
    thread_id: Optional[str] = None,
) -> RunnableConfig:
    base = instance.build_config()
    configurable = dict(base.get("configurable", {}))
    if overrides:
        configurable = _deep_update(configurable, overrides)
    if thread_id:
        configurable["thread_id"] = thread_id
    else:
        configurable.setdefault("thread_id", str(uuid4()))
    return RunnableConfig(configurable=configurable)


def _messages_to_list(messages: Iterable[BaseMessage] | None) -> list[BaseMessage]:
    if not messages:
        return []
    return list(messages)


def _message_text(message: BaseMessage) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, Mapping):
                parts.append(str(item.get("text", "")))
            else:
                parts.append(str(item))
        return "".join(parts)
    return str(content)


def _extract_latest_clarification(messages: Sequence[BaseMessage]) -> Optional[str]:
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            text = _message_text(message).strip()
            if text:
                return text
    return None


def _next_clarification_answer(
    question: str,
    index: int,
    responses: Iterator[str] | None,
    responder: ClarificationResponder | None,
) -> str:
    if responses is not None:
        try:
            return next(responses)
        except StopIteration as exc:  # pragma: no cover - defensive branch
            raise ClarificationMissingError(question, index) from exc
    if responder is None:
        raise ClarificationMissingError(question, index)
    answer = responder(question, index)
    if answer is None:
        raise ClarificationMissingError(question, index)
    return answer


def _write_markdown(
    output_path: Path,
    *,
    title: str,
    topic: str,
    final_report: str,
    clarifications: Sequence[tuple[str, str]],
    metadata: Mapping[str, Any] | None,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [f"# {title}", ""]
    lines.append(f"**生成时间**: {timestamp}")
    lines.append("")
    lines.append(f"**研究主题**: {topic}")
    lines.append("")
    if clarifications:
        lines.append("## 澄清记录")
        for idx, (question, answer) in enumerate(clarifications, start=1):
            lines.append(f"- 问题{idx}: {question}")
            lines.append(f"  - 回答: {answer}")
        lines.append("")
    if metadata:
        summary = metadata.get("summary")
        if summary:
            lines.append("## 配置摘要")
            if isinstance(summary, str):
                lines.append(summary)
            elif isinstance(summary, Sequence):
                for item in summary:
                    lines.append(f"- {item}")
            lines.append("")
    lines.append("## 研究报告")
    lines.append("")
    lines.append(final_report)
    lines.append("")
    output_path.write_text("\n".join(lines), encoding="utf-8")


async def run_research_session(
    instance_id: str,
    user_prompt: str,
    *,
    dotenv_path: str | os.PathLike[str] | None = ".env",
    overrides: Mapping[str, Any] | None = None,
    clarification_responses: Sequence[str] | Iterator[str] | None = None,
    clarification_callback: ClarificationResponder | None = None,
    output_path: str | os.PathLike[str] | None = None,
    thread_id: Optional[str] = None,
    graph=deep_researcher,
) -> ResearchRunResult:
    """Execute a research session using a registered YAML instance."""

    load_environment(dotenv_path)
    instance = load_instance(instance_id)
    runnable_config = _prepare_runnable_config(
        instance,
        overrides,
        thread_id=thread_id,
    )
    initial_state = instance.build_initial_state(user_prompt)
    pending_state = dict(initial_state)
    responses_iter: Iterator[str] | None = None
    if clarification_responses is not None:
        responses_iter = iter(clarification_responses)
    clarification_log: list[tuple[str, str]] = []

    while True:
        final_state = await graph.ainvoke(pending_state, runnable_config)
        final_report = str(final_state.get("final_report", "") or "")
        if final_report.strip():
            output_file: Optional[Path] = None
            if output_path:
                path = Path(output_path)
                title = str(instance.metadata.get("display_name") or instance.name)
                metadata = instance.metadata.get("extra", {}) if isinstance(instance.metadata, Mapping) else {}
                _write_markdown(
                    path,
                    title=title,
                    topic=user_prompt,
                    final_report=final_report,
                    clarifications=clarification_log,
                    metadata=metadata,
                )
                output_file = path
            return ResearchRunResult(
                final_state=final_state,
                final_report=final_report,
                clarifications=tuple(clarification_log),
                output_path=output_file,
            )
        messages = _messages_to_list(final_state.get("messages"))
        question = _extract_latest_clarification(messages)
        if not question:
            raise RuntimeError(
                "Research session ended without a final report or clarification question."
            )
        answer = _next_clarification_answer(
            question,
            len(clarification_log),
            responses_iter,
            clarification_callback,
        )
        clarification_log.append((question, answer))
        updated_messages = messages + [HumanMessage(content=answer)]
        pending_state = {
            "messages": updated_messages,
            "supervisor_messages": [],
            "research_brief": None,
            "raw_notes": [],
            "notes": [],
            "final_report": "",
        }


def run_research_session_sync(*args, **kwargs) -> ResearchRunResult:
    """Synchronous wrapper around :func:`run_research_session`."""

    return asyncio.run(run_research_session(*args, **kwargs))


__all__ = [
    "ClarificationMissingError",
    "ClarificationResponder",
    "ResearchRunResult",
    "load_environment",
    "run_research_session",
    "run_research_session_sync",
]
