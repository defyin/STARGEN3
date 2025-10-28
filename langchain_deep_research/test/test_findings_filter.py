import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "langchain_deep_research"
SRC_ROOT = PACKAGE_ROOT / "src"

for candidate in (PACKAGE_ROOT, SRC_ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))


from open_deep_research.deep_researcher import (  # noqa: E402
    _filter_findings_by_required_sources,
    _render_findings_for_prompt,
)
from open_deep_research.utils import KnowledgeBaseSource, SourceCatalog, WebSource  # noqa: E402


SAMPLE_FINDINGS = """--- SOURCE 1: Global Outlook (2023) ---
URL: https://example.com/outlook
SUMMARY:
The market reached $100B in 2023 with strong growth projections.

--- SOURCE 2: Regional Analysis (2024) ---
URL: https://example.com/region
SUMMARY:
APAC contributed 45% of new revenue last year.

补充说明：监管指南正在更新，需关注风险评估流程。[KB1]

内部备忘：培训方案已上线。[KB2]
"""


@pytest.mark.parametrize(
    "required_ids, expected_sources",
    [
        (["1"], ["--- SOURCE 1: Global Outlook (2023) ---"]),
        (["2"], ["--- SOURCE 2: Regional Analysis (2024) ---"]),
        (["KB1"], ["监管指南正在更新"]),
        (["KB2"], ["内部备忘"]),
        (["1", "KB2"], ["--- SOURCE 1: Global Outlook (2023) ---", "内部备忘"]),
        (["[KB1]", "[2]"], ["--- SOURCE 2: Regional Analysis (2024) ---", "监管指南正在更新"]),
    ],
)
def test_filter_findings_by_required_sources(required_ids, expected_sources):
    filtered = _filter_findings_by_required_sources(SAMPLE_FINDINGS, required_ids)
    for snippet in expected_sources:
        assert snippet in filtered
    # ensure unrelated content is removed when ids supplied
    if required_ids:
        if {"1", "KB2"} == {rid.strip("[]") for rid in required_ids}:
            assert "--- SOURCE 2: Regional Analysis (2024) ---" not in filtered


def test_filter_findings_returns_original_when_no_match():
    filtered = _filter_findings_by_required_sources(SAMPLE_FINDINGS, ["99", "KB9"])
    assert filtered == SAMPLE_FINDINGS


def test_render_findings_for_prompt_strips_source_headers():
    catalog = SourceCatalog(
        web_sources=[WebSource(title="Global Outlook (2023)", url="https://example.com/outlook")]
    )
    rendered = _render_findings_for_prompt(SAMPLE_FINDINGS, catalog)
    assert "--- SOURCE" not in rendered
    assert "[1] Global Outlook (2023)" in rendered
    assert "URL:" not in rendered


def test_render_findings_for_prompt_appends_missing_kb_entries():
    catalog = SourceCatalog(
        knowledge_base_sources=[
            KnowledgeBaseSource(identifier="KB1", collection="测试集合", document="案例文档"),
            KnowledgeBaseSource(identifier="KB2", collection="测试集合", document="内部备忘"),
        ]
    )
    rendered = _render_findings_for_prompt("--- SOURCE 1: Only Web ---", catalog)
    assert "[KB1] Collection: 测试集合 | Document: 案例文档" in rendered
