from types import SimpleNamespace, ModuleType

import pytest
from langchain_core.runnables import RunnableConfig


dummy_tool_extra = ModuleType("tool_extra")
dummy_tool_extra.create_forward_semantic_tool = lambda *args, **kwargs: None


@pytest.mark.asyncio
async def test_allocate_strict_section_sources_assigns_missing_ids(monkeypatch):
    import sys

    sys.modules.setdefault("tool_extra", dummy_tool_extra)

    from open_deep_research import deep_researcher
    from open_deep_research.state import ReportOutline, ReportOutlineSection

    outline = ReportOutline(
        sections=[
            ReportOutlineSection(key="intro", title="研究背景与问题定义"),
            ReportOutlineSection(key="findings", title="核心发现", required_source_ids=["1"]),
        ]
    )

    findings = "研究结果显示需要引用[1]和[KB2]来支持背景说明。"
    source_catalog_text = (
        "### External Sources (cite as [n])\n"
        "[1] 外部来源: https://example.com\n"
        "### Knowledge Base Sources (cite as [KBn])\n"
        "[KB2] Collection: 测试集合 | Document: 案例文档\n"
    )

    class DummyModel:
        def with_retry(self, *args, **kwargs):
            return self

        def with_config(self, *args, **kwargs):
            return self

        async def ainvoke(self, messages):
            return SimpleNamespace(
                content='{"sections": [{"key": "intro", "required_source_ids": ["1", "KB2"]}]}'
            )

    monkeypatch.setattr(deep_researcher, "configurable_model", DummyModel())

    configurable = SimpleNamespace(
        final_report_mode="strict",
        research_model="stub-model",
        research_model_max_tokens=8000,
        max_structured_output_retries=1,
        prompt_overrides=None,
        enable_instance_logging=False,
    )

    updated_outline = await deep_researcher._allocate_strict_section_sources(
        configurable,
        RunnableConfig(configurable={}),
        outline,
        findings,
        source_catalog_text,
        research_brief="研究摘要",
        messages_blob="对话记录",
    )

    assert updated_outline.sections[0].required_source_ids == ["1", "KB2"]
    # Pre-existing assignments remain untouched
    assert updated_outline.sections[1].required_source_ids == ["1"]
