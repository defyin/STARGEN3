import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.runnables import RunnableConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "langchain_deep_research"
SRC_ROOT = PACKAGE_ROOT / "src"

for candidate in (PACKAGE_ROOT, SRC_ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from open_deep_research import deep_researcher
from open_deep_research.state import ReportOutlineSection
from open_deep_research.utils import SourceCatalog, WebSource


SAMPLE_FINDINGS = """--- SOURCE 1: Global Outlook (2023) ---
URL: https://example.com/outlook
SUMMARY:
The market reached $100B in 2023 with strong growth projections.
"""


@pytest.mark.asyncio
async def test_write_report_section_uses_clean_findings(monkeypatch):
    captured_prompts: list[str] = []

    class DummyModel:
        def with_retry(self, *args, **kwargs):
            return self

        def with_config(self, *args, **kwargs):
            return self

        async def ainvoke(self, messages):
            message = messages[0]
            captured_prompts.append(getattr(message, "content", ""))
            return SimpleNamespace(content="## 测试章节\n生成内容")

    monkeypatch.setattr(deep_researcher, "configurable_model", DummyModel())
    monkeypatch.setattr(deep_researcher, "get_model_config_for_init_chat_model", lambda *args, **kwargs: {})

    section = ReportOutlineSection(
        key="test",
        title="测试章节",
        objectives="目标描述",
        prompt_template="## {section_title}\n\n{findings}\nMin: {min_characters}",
        min_characters=500,
    )
    source_catalog = SourceCatalog(
        web_sources=[WebSource(title="Global Outlook (2023)", url="https://example.com/outlook")]
    )
    result = await deep_researcher._write_report_section(
        configurable=SimpleNamespace(
            max_structured_output_retries=1,
            prompt_overrides=None,
            enable_instance_logging=False,
        ),
        runnable_config=RunnableConfig(configurable={}),
        section=section,
        source_catalog_text=source_catalog.to_prompt_block(),
        source_catalog=source_catalog,
        research_brief="研究概述",
        messages_blob="对话记录",
        findings=SAMPLE_FINDINGS,
        written_sections=[],
        model_name="stub-model",
        model_max_tokens=8000,
    )

    assert result.startswith("## 测试章节")
    assert captured_prompts, "模型调用的提示应被捕捉"
    prompt_text = captured_prompts[0]
    assert "--- SOURCE" not in prompt_text
    assert "[1] Global Outlook (2023)" in prompt_text
    assert "URL:" not in prompt_text
    assert "500" in prompt_text
