"""High-level helpers for running deep research sessions based on YAML instances."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import threading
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


class ResearchCancelledError(RuntimeError):
    """Raised when a research run has been cancelled."""

    def __init__(self, message: str = "Research run cancelled") -> None:
        super().__init__(message)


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


def _normalize_override_value(value: Any) -> Any:
    """Recursively strip LangGraph override directives from state payloads."""

    if isinstance(value, Mapping):
        if value.get("type") == "override":
            return _normalize_override_value(value.get("value"))
        return {k: _normalize_override_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_override_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_normalize_override_value(item) for item in value)
    return value


def _normalize_state(state: Mapping[str, Any]) -> dict[str, Any]:
    """Return a plain dict with override wrappers resolved."""

    return {key: _normalize_override_value(value) for key, value in state.items()}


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


def _flag_is_true(value: Any) -> bool:
    if isinstance(value, dict):
        return bool(value.get("value"))
    return bool(value)


def _fallback_clarification_prompt(
    outline_request: bool,
    outline_confirmation: bool,
    brief_confirmation: bool,
) -> str:
    if outline_request:
        return (
            "请按照提示提供本次报告的章节结构（标题、要点、预计篇幅），以便继续研究。"
        )
    if outline_confirmation:
        return "请确认先前的大纲是否需要调整，并说明修改方向。"
    if brief_confirmation:
        return "请确认研究摘要内容或指出需要修改的部分。"
    return "请补充必要的信息，以便继续研究。"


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
    cancel_event: Optional[threading.Event] = None,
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
        if cancel_event and cancel_event.is_set():
            raise ResearchCancelledError()
        final_state_raw = await graph.ainvoke(pending_state, runnable_config)
        final_state = (
            _normalize_state(final_state_raw)
            if isinstance(final_state_raw, Mapping)
            else final_state_raw
        )
        if cancel_event and cancel_event.is_set():
            raise ResearchCancelledError()
        final_report = str(final_state.get("final_report", "") or "")
        outline_request_pending = _flag_is_true(final_state.get("outline_request_pending"))
        outline_confirmation_pending = _flag_is_true(final_state.get("outline_confirmation_pending"))
        brief_confirmation_pending = _flag_is_true(
            final_state.get("research_brief_confirmation_pending")
        )

        pending_custom_outline = outline_request_pending or outline_confirmation_pending
        pending_research_brief = brief_confirmation_pending
        pending_clarification = pending_custom_outline or pending_research_brief

        if pending_clarification:
            final_report = ""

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
        if cancel_event and cancel_event.is_set():
            raise ResearchCancelledError()
        messages = _messages_to_list(final_state.get("messages"))
        question = _extract_latest_clarification(messages)
        if question is None and pending_clarification:
            question = _fallback_clarification_prompt(
                outline_request_pending,
                outline_confirmation_pending,
                brief_confirmation_pending,
            )
        if not question:
            raise RuntimeError(
                "Research session ended without a final report or clarification question."
            )
        if cancel_event and cancel_event.is_set():
            raise ResearchCancelledError()
        answer = _next_clarification_answer(
            question,
            len(clarification_log),
            responses_iter,
            clarification_callback,
        )
        if cancel_event and cancel_event.is_set():
            raise ResearchCancelledError()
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
        preserved_keys = {
            key: value
            for key, value in final_state.items()
            if key
            not in {
                "messages",
                "supervisor_messages",
                "research_brief",
                "raw_notes",
                "notes",
                "final_report",
            }
        }
        if preserved_keys:
            pending_state.update(preserved_keys)


def run_research_session_sync(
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
    cancel_event: Optional[threading.Event] = None,
) -> ResearchRunResult:
    """Synchronous wrapper around :func:`run_research_session`."""

    return asyncio.run(
        run_research_session(
            instance_id,
            user_prompt,
            dotenv_path=dotenv_path,
            overrides=overrides,
            clarification_responses=clarification_responses,
            clarification_callback=clarification_callback,
            output_path=output_path,
            thread_id=thread_id,
            graph=graph,
            cancel_event=cancel_event,
        )
    )


__all__ = [
    "ClarificationMissingError",
    "ClarificationResponder",
    "ResearchRunResult",
    "ResearchCancelledError",
    "load_environment",
    "run_research_session",
    "run_research_session_sync",
]
