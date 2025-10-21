#!/usr/bin/env python3
"""
Tests covering the custom-outline clarification flow.
"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
PROJECT_ROOT = REPO_ROOT.parent
DOCSGPT_ROOT = PROJECT_ROOT / "DocsGPT"

for candidate in (REPO_ROOT, SRC_DIR, PROJECT_ROOT, DOCSGPT_ROOT):
    if candidate.exists() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

import pytest
from langchain_core.messages import HumanMessage

from open_deep_research.instances import load_instance
from open_deep_research.state import OutlinePlan, OutlineSectionSpec, ClarifyWithUser
import open_deep_research.deep_researcher as dr
from langgraph.types import Command
from langchain_core.messages import AIMessage
from application.writing.service import WritingService, DEFAULT_WRITING_CONFIG
import application.writing.deep_research as dr_service
from open_deep_research.session_runner import ClarificationMissingError, run_research_session
from open_deep_research.utils import SourceCatalog, WebSource, KnowledgeBaseSource


@pytest.fixture(scope="module", autouse=True)
def _ensure_env():
    """Ensure mandatory env variables for instance loading."""
    os.environ.setdefault("FORWARD_SEMANTIC_API_KEY", "test-key")


@asynccontextmanager
async def _patched_model(monkeypatch):
    """Patch configurable_model while yielding a tracker."""

    class Tracker:
        def __init__(self):
            self.calls = 0

        def with_structured_output(self, schema):
            self.calls += 1
            return self

        def with_retry(self, **_kwargs):
            return self

        def with_config(self, *_args, **_kwargs):
            return self

        async def ainvoke(self, _messages):
            return ClarifyWithUser(
                need_clarification=False,
                question="",
                verification="",
            )

    tracker = Tracker()
    monkeypatch.setattr(dr, "configurable_model", tracker)
    try:
        yield tracker
    finally:
        # No restoration required; monkeypatch handles it.
        ...


@asynccontextmanager
async def _patched_brief_generator(monkeypatch, brief_text: str = "自动摘要"):
    """Stub brief generation and RAG injections."""

    class StubModel:
        def __init__(self):
            self.calls = 0

        def with_structured_output(self, schema):
            return self

        def with_retry(self, **_kwargs):
            return self

        def with_config(self, *_args, **_kwargs):
            return self

        async def ainvoke(self, _messages):
            self.calls += 1
            return AIMessage(content=brief_text)

    async def _fake_kb(*_args, **_kwargs):
        return ""

    model = StubModel()
    monkeypatch.setattr(dr, "configurable_model", model)
    monkeypatch.setattr(dr, "build_node_knowledge_block", _fake_kb)
    try:
        yield model
    finally:
        ...

@pytest.mark.asyncio
async def test_custom_outline_skips_initial_model(monkeypatch):
    instance = load_instance("gemini_forward_rag_custom")
    runnable_config = instance.build_config()
    state = instance.build_initial_state("测试主题")

    async with _patched_model(monkeypatch) as tracker:
        command = await dr.clarify_with_user(state, runnable_config)

    assert command.goto == "collect_user_outline"
    assert tracker.calls == 0


@pytest.mark.asyncio
async def test_custom_outline_uses_model_after_outline(monkeypatch):
    instance = load_instance("gemini_forward_rag_custom")
    runnable_config = instance.build_config()
    state = instance.build_initial_state("测试主题")

    outline = OutlinePlan(
        sections=[OutlineSectionSpec(key="intro", title="引言", instructions="")],
        notes=None,
    )
    state["user_outline"] = outline
    state["messages"].append(HumanMessage(content="用户补充信息"))

    async with _patched_model(monkeypatch) as tracker:
        command = await dr.clarify_with_user(state, runnable_config)

    assert tracker.calls == 0
    assert command.goto == "confirm_research_brief"


@pytest.mark.asyncio
async def test_collect_user_outline_initial_prompt():
    instance = load_instance("gemini_forward_rag_custom")
    runnable_config = instance.build_config()
    state = instance.build_initial_state("定制章节测试")

    state["outline_request_pending"] = False
    state["outline_confirmation_pending"] = False
    state["user_outline"] = None

    command: Command = await dr.collect_user_outline(state, runnable_config)

    assert command.goto == dr.END
    assert "messages" in command.update
    prompt_message = command.update["messages"][0]
    assert isinstance(prompt_message, AIMessage)
    assert "章节结构" in prompt_message.content
    assert prompt_message.content.strip().endswith("？")
    pending_flag = command.update.get("outline_request_pending")
    assert isinstance(pending_flag, dict)
    assert pending_flag.get("value") is True


@pytest.mark.asyncio
async def test_collect_user_outline_routes_to_confirmation():
    instance = load_instance("gemini_forward_rag_custom")
    runnable_config = instance.build_config()
    state = instance.build_initial_state("定制章节测试")

    outline = OutlinePlan(
        sections=[OutlineSectionSpec(key="intro", title="引言", instructions="")],
        notes=None,
    )
    state["user_outline"] = outline
    state["outline_request_pending"] = False
    state["outline_confirmation_pending"] = False

    command: Command = await dr.collect_user_outline(state, runnable_config)

    assert command.goto == "confirm_research_brief"


class _DummyConfigService:
    def __init__(self):
        self._config = DEFAULT_WRITING_CONFIG.copy()

    def get_global_config(self):
        return dict(self._config)

    def upsert_global_config(self, payload):
        self._config.update(payload or {})
        return dict(self._config)


def test_writing_service_surface_clarification(monkeypatch):
    service = WritingService(config_service=_DummyConfigService())

    def _fake_run_session_sync(instance_id, prompt, **kwargs):
        raise ClarificationMissingError("请提供章节大纲与要点", 0)

    monkeypatch.setattr(
        dr_service, "run_session_sync", _fake_run_session_sync, raising=True
    )

    result = service.generate("测试主题", agent_id="gemini_forward_rag_custom")

    assert result["requiresClarification"] is True
    assert result["response"] == "请提供章节大纲与要点"
    clarification = result["clarification"]
    assert clarification["question"] == "请提供章节大纲与要点"
    assert clarification["index"] == 0
    assert clarification["agent_id"] == "gemini_forward_rag_custom"


class _PendingOutlineGraph:
    async def ainvoke(self, state, config):
        return {
            "messages": [AIMessage(content="请提供章节结构，以便继续写作。")],
            "final_report": "",
            "outline_request_pending": True,
        }


class _PendingBriefGraph:
    async def ainvoke(self, state, config):
        return {
            "messages": [],
            "final_report": "（不应返回）",
            "research_brief_confirmation_pending": True,
        }


@pytest.mark.asyncio
async def test_run_session_raises_for_pending_outline():
    with pytest.raises(ClarificationMissingError) as excinfo:
        await run_research_session(
            "gemini_forward_rag_custom",
            "测试主题",
            graph=_PendingOutlineGraph(),
        )
    assert "章节结构" in excinfo.value.question


@pytest.mark.asyncio
async def test_run_session_raises_for_pending_brief_without_message():
    with pytest.raises(ClarificationMissingError) as excinfo:
        await run_research_session(
            "gemini_forward_rag_custom",
            "测试主题",
            graph=_PendingBriefGraph(),
        )
    assert "研究摘要" in excinfo.value.question


class _OutlineFlowGraph:
    """Mock graph that mirrors the custom-outline handshake with override markers."""

    def __init__(self):
        self.step = 0

    async def ainvoke(self, state, config):  # noqa: D401
        messages = list(state.get("messages", []))
        notes = list(state.get("notes", []))
        raw_notes = list(state.get("raw_notes", []))

        if self.step == 0:
            self.step += 1
            question = "请提供章节结构"
            return {
                "messages": messages + [AIMessage(content=question)],
                "supervisor_messages": [],
                "research_brief": None,
                "raw_notes": raw_notes,
                "notes": notes,
                "final_report": "",
                "outline_request_pending": True,
                "outline_confirmation_pending": False,
                "research_brief_confirmation_pending": False,
                "user_outline_draft": None,
                "user_outline": None,
                "outline_last_user_message": {"type": "override", "value": "user-topic"},
            }

        if self.step == 1:
            self.step += 1
            outline = OutlinePlan(
                sections=[
                    OutlineSectionSpec(
                        key="intro",
                        title="引言",
                        instructions="概述研究背景与目标。",
                    )
                ],
                notes=None,
            )
            confirm_prompt = "请确认大纲"
            return {
                "messages": messages + [AIMessage(content=confirm_prompt)],
                "supervisor_messages": [],
                "research_brief": None,
                "raw_notes": raw_notes,
                "notes": notes,
                "final_report": "",
                "outline_request_pending": False,
                "outline_confirmation_pending": True,
                "research_brief_confirmation_pending": False,
                "user_outline_draft": {"type": "override", "value": outline},
                "user_outline": None,
            }

        self.step += 1
        outline_draft = state.get("user_outline_draft")
        if not isinstance(outline_draft, OutlinePlan):
            raise TypeError(
                f"user_outline_draft expected OutlinePlan, got {type(outline_draft).__name__}"
            )
        completion_message = "大纲已确认，开始撰写报告。"
        final_report = "# 最终报告\n\n这是测试报告内容。"
        return {
            "messages": messages + [AIMessage(content=completion_message)],
            "supervisor_messages": [],
            "research_brief": "测试研究摘要",
            "raw_notes": raw_notes,
            "notes": notes + ["确认完成"],
            "final_report": final_report,
            "outline_request_pending": False,
            "outline_confirmation_pending": False,
            "research_brief_confirmation_pending": False,
            "user_outline_draft": outline_draft,
            "user_outline": outline_draft,
        }


@pytest.mark.asyncio
async def test_run_session_normalizes_override_wrappers():
    graph = _OutlineFlowGraph()
    responses = [
        "- 引言：介绍背景\n- 核心分析：关键要点",
        "确认",
    ]
    result = await run_research_session(
        "gemini_forward_rag_custom",
        "测试主题",
        clarification_responses=responses,
        graph=graph,
    )

    assert result.final_report.startswith("# 最终报告")
    assert result.clarifications == (
        ("请提供章节结构", "- 引言：介绍背景\n- 核心分析：关键要点"),
        ("请确认大纲", "确认"),
    )
    assert isinstance(result.final_state.get("user_outline"), OutlinePlan)


@pytest.mark.asyncio
async def test_confirm_research_brief_auto_confirms_without_user(monkeypatch):
    instance = load_instance("gemini_forward_rag_custom")
    runnable_config = instance.build_config()
    state = instance.build_initial_state("自动摘要测试")

    outline = OutlinePlan(
        sections=[OutlineSectionSpec(key="intro", title="引言", instructions="简述背景")],
        notes=None,
    )
    state["user_outline"] = outline.model_dump(mode="python")
    state["messages"].append(HumanMessage(content="这是大纲"))

    custom_settings = runnable_config.setdefault("configurable", {}).setdefault("custom_outline", {})
    custom_settings["require_research_brief_confirmation"] = False

    async with _patched_brief_generator(monkeypatch, brief_text="自动摘要内容"):
        command = await dr.confirm_research_brief(state, runnable_config)

    assert command.goto == "write_research_brief"
    updates = command.update
    brief_update = updates.get("research_brief")
    assert brief_update == "自动摘要内容"
    pending_flag = updates.get("research_brief_confirmation_pending")
    assert isinstance(pending_flag, dict)
    assert pending_flag.get("value") is False
    assert "messages" not in updates


def test_kb_citations_retain_identifiers():
    catalog = SourceCatalog(
        web_sources=[
            WebSource(title="Web One", url="https://example.com/1", snippet="Summary one"),
            WebSource(title="Web Two", url="https://example.com/2"),
        ],
        knowledge_base_sources=[
            KnowledgeBaseSource(identifier="KB1", collection="col", document="doc1")
        ],
        alias_map={"1": 1, "2": 2},
    )
    text = "结合网络资料[1]、[来源2]及知识库信息[KB1]进行分析。"
    normalized = dr._normalize_inline_citations(text, catalog)
    normalized = dr._normalize_kb_citations(normalized, catalog)
    assert "[1]" in normalized
    assert "[2]" in normalized
    assert "[KB1]" in normalized


def test_structured_sources_include_web_and_kb():
    catalog = SourceCatalog(
        web_sources=[
            WebSource(title="Web One", url="https://example.com/1", snippet="Summary one"),
            WebSource(title="Web Two", url="https://example.com/2"),
        ],
        knowledge_base_sources=[
            KnowledgeBaseSource(identifier="KB1", collection="col", document="doc1")
        ],
    )
    entries = dr._build_structured_sources(catalog)
    assert any(entry.get("link") == "https://example.com/1" and entry.get("citation") == "[1]" for entry in entries)
    kb_entry = next((entry for entry in entries if entry.get("type") == "knowledge_base"), None)
    assert kb_entry is not None
    assert kb_entry.get("citation") == "[KB1]"
    assert "col" in kb_entry.get("text", "")


def test_inline_citations_drop_unresolved_indices():
    catalog = SourceCatalog(
        web_sources=[
            WebSource(title="Web One", url="https://example.com/1"),
            WebSource(title="Web Two", url="https://example.com/2"),
        ],
        knowledge_base_sources=[
            KnowledgeBaseSource(identifier="KB1", collection="col", document="doc1")
        ],
        alias_map={"1": 1, "2": 2},
    )
    text = "参考研究[1, 99, 来源200, 2, KB1]"
    normalized = dr._normalize_inline_citations(text, catalog)
    normalized = dr._normalize_kb_citations(normalized, catalog)
    assert "[1, 2]" in normalized
    assert "[99]" not in normalized
    assert "[200]" not in normalized
    assert "[KB1]" in normalized


def test_inline_citations_remove_empty_brackets():
    catalog = SourceCatalog(
        web_sources=[
            WebSource(title="Web One", url="https://example.com/1"),
        ],
        knowledge_base_sources=[],
        alias_map={"1": 1},
    )
    text = "这是一段文字[来源999]"
    normalized = dr._normalize_inline_citations(text, catalog)
    assert "[" not in normalized


class _MultiStageGraph:
    """Simulates outline confirmation followed by research brief confirmation."""

    def __init__(self):
        self.iteration = 0

    async def ainvoke(self, state, config):
        messages = list(state.get("messages", []))
        outline_plan = OutlinePlan(
            sections=[
                OutlineSectionSpec(
                    key="intro",
                    title="引言",
                    instructions="",
                    min_characters=300,
                )
            ],
            notes=None,
        )

        if self.iteration == 0:
            self.iteration += 1
            return {
                "messages": messages + [AIMessage(content="请提供章节结构")],
                "final_report": "",
                "outline_request_pending": True,
                "outline_confirmation_pending": False,
                "research_brief_confirmation_pending": False,
            }

        if self.iteration == 1:
            self.iteration += 1
            return {
                "messages": messages + [AIMessage(content="请确认大纲")],
                "final_report": "",
                "outline_request_pending": False,
                "outline_confirmation_pending": True,
                "research_brief_confirmation_pending": False,
                "user_outline_draft": {"type": "override", "value": outline_plan},
            }

        if self.iteration == 2:
            self.iteration += 1
            return {
                "messages": messages + [AIMessage(content="以下是研究摘要草稿，请确认")],
                "final_report": "",
                "outline_request_pending": False,
                "outline_confirmation_pending": False,
                "research_brief_confirmation_pending": True,
                "user_outline": {"type": "override", "value": outline_plan},
                "research_brief_draft": {"type": "override", "value": "摘要草稿"},
            }

        self.iteration += 1
        return {
            "messages": messages + [AIMessage(content="研究流程已完成")],
            "final_report": "# 最终报告\n内容",
            "outline_request_pending": False,
            "outline_confirmation_pending": False,
            "research_brief_confirmation_pending": False,
            "user_outline": {"type": "override", "value": outline_plan},
            "research_brief": {"type": "override", "value": "摘要草稿"},
        }


@pytest.mark.asyncio
async def test_run_session_handles_outline_and_brief_confirmation():
    graph = _MultiStageGraph()
    responses = [
        "- 引言",
        "确认大纲",
        "确认摘要",
    ]

    result = await run_research_session(
        "gemini_forward_rag_custom",
        "测试主题",
        clarification_responses=responses,
        graph=graph,
    )

    assert result.final_report.startswith("# 最终报告")
    assert result.clarifications == (
        ("请提供章节结构", "- 引言"),
        ("请确认大纲", "确认大纲"),
        ("以下是研究摘要草稿，请确认", "确认摘要"),
    )
