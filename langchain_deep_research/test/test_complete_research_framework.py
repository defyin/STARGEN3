#!/usr/bin/env python3
"""
完整研究框架测试
目标：通过YAML实例加载完整深度研究框架，演示多轮澄清与Markdown输出。
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional, Sequence

try:
    from logging_config import get_logger
except ImportError:  # pragma: no cover - fallback
    import logging

    def get_logger(name=None):
        logging.basicConfig(level=logging.INFO)
        return logging.getLogger(name)

import yaml
from langchain_core.runnables import RunnableConfig


logger = get_logger(__name__)


DEEP_RESEARCH_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = DEEP_RESEARCH_ROOT.parent
DOCSGPT_ROOT = REPO_ROOT / "DocsGPT"
SRC_DIR = DEEP_RESEARCH_ROOT / "src"

for candidate in (DEEP_RESEARCH_ROOT, SRC_DIR, REPO_ROOT, DOCSGPT_ROOT):
    if candidate.exists() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from langchain_core.messages import HumanMessage
from open_deep_research.configuration import Configuration
from open_deep_research.instances import InstanceRegistry
from open_deep_research.session_runner import (
    ClarificationMissingError,
    ResearchRunResult,
    load_environment,
    run_research_session,
)
from open_deep_research.rag_service import build_node_knowledge_block
from open_deep_research.deep_researcher import _build_strict_outline

DEFAULT_INSTANCE_ID = "gemini_forward_rag_complete"
DEFAULT_TOPIC = "人工智能在教育领域的应用现状与发展前景"

os.environ.setdefault("FORWARD_SEMANTIC_API_KEY", "test-forward-semantic-key")


def test_instance_final_report_modes():
    registry = InstanceRegistry()

    free_instance = registry.get("gemini_forward_rag_complete")
    strict_instance = registry.get("gemini_forward_rag_strict")
    custom_instance = registry.get("gemini_forward_rag_custom")

    free_config = Configuration.from_runnable_config(free_instance.build_config())
    strict_config = Configuration.from_runnable_config(strict_instance.build_config())
    custom_config = Configuration.from_runnable_config(custom_instance.build_config())

    assert free_config.final_report_mode == "auto"
    assert free_config.final_report_sections == []

    assert strict_config.final_report_mode == "strict"
    assert len(strict_config.final_report_sections) == 3
    assert strict_config.final_report_sections[0].title == "研究背景与问题定义"
    assert strict_config.final_report_sections[0].continuations

    assert custom_config.final_report_mode == "auto"
    assert custom_config.custom_outline.enabled is True
    assert custom_config.custom_outline.max_outline_retries == 2
    assert custom_config.custom_outline.require_research_brief_confirmation is True


def test_build_strict_outline_from_configuration():
    registry = InstanceRegistry()
    strict_instance = registry.get("gemini_forward_rag_strict")
    strict_config = Configuration.from_runnable_config(strict_instance.build_config())

    outline = _build_strict_outline(strict_config)
    assert outline is not None
    assert len(outline.sections) == 3

    intro_section = outline.sections[0]
    assert intro_section.prompt_template is not None
    assert intro_section.min_characters == 400
    assert len(intro_section.continuations) == 1
    assert intro_section.continuations[0].min_characters == 700


class _MockGraph:
    """Offline mock graph for quick smoke testing."""

    async def ainvoke(self, state, config):
        configuration = Configuration.from_runnable_config(config)
        messages = state.get("messages", [])
        query_text = ""
        if messages:
            last_message = messages[-1]
            if isinstance(last_message, HumanMessage):
                query_text = str(last_message.content)
        if not query_text and messages:
            query_text = str(messages[0])

        briefing_kb = await build_node_knowledge_block(
            configuration, "write_research_brief", query_text
        )
        supervisor_kb = await build_node_knowledge_block(
            configuration, "supervisor", query_text
        )
        final_kb = await build_node_knowledge_block(
            configuration, "final_report_generation", query_text
        )

        sections: list[str] = []
        if briefing_kb:
            sections.append("## 简报阶段参考\n" + briefing_kb)
        if supervisor_kb:
            sections.append("## 规划阶段参考\n" + supervisor_kb)
        if final_kb:
            sections.append("## 写作阶段参考\n" + final_kb)

        final_report = (
            "# 模拟研究报告\n\n"
            f"原始问题：{query_text or '（未提供）'}\n\n"
            + ("\n\n".join(sections) if sections else "当前无可用知识库摘录。")
        )

        return {
            "final_report": final_report,
            "messages": messages,
            "notes": sections,
            "raw_notes": sections,
        }


def _print_configuration(config: Configuration, instance_id: str, source_path: Optional[Path]) -> None:
    logger.info("📊 配置概览：")
    logger.info("   - 实例ID      : %s", instance_id)
    if source_path:
        logger.info("   - 配置文件    : %s", source_path)
    logger.info("   - RAG启用     : %s", config.rag_enabled)
    logger.info("   - 搜索API     : %s", config.search_api.value)
    logger.info("   - 允许澄清    : %s", config.allow_clarification)
    logger.info("   - RAG集合     : %s", config.rag_active_collections)
    logger.info("   - 嵌入模型    : %s", config.rag_embedding_model)
    logger.info("   - 研究模型    : %s", config.research_model)
    logger.info("   - 写作模型    : %s", config.final_report_model)


def _prompt_topic(default: str) -> str:
    try:
        user_input = input(f"🎯 请输入研究主题（回车使用默认主题: {default}）：").strip()
    except EOFError:
        user_input = ""
    return user_input or default


def _interactive_responder(question: str, index: int) -> str:
    logger.info("🤖 澄清问题#%s: %s", index + 1, question)
    try:
        answer = input("请输入回答（回车表示无额外信息）：").strip()
    except EOFError:
        answer = ""
    return answer or "（无额外信息）"


def _resolve_output_path(instance_metadata: dict) -> Path:
    extra = instance_metadata.get("extra") if isinstance(instance_metadata, dict) else None
    filename = None
    if isinstance(extra, dict):
        filename = extra.get("output_filename")
    if not filename:
        filename = "complete_research_framework_result.md"
    return Path(filename)


def _resolve_instance(
    instance_id: str,
    *,
    config_path: Optional[Path] = None,
    instances_root: Optional[Path] = None,
):
    if config_path is not None:
        resolved = config_path.expanduser().resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"指定的实例配置文件不存在: {resolved}")
        with resolved.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        discovered_id = str(data.get("id") or resolved.stem)
        registry = InstanceRegistry(root=resolved.parent)
        spec = registry.get_spec(discovered_id)
        return registry.get(spec.id), spec.id, spec.source_path

    if instances_root is not None:
        registry = InstanceRegistry(root=instances_root.expanduser().resolve())
        spec = registry.get_spec(instance_id)
        return registry.get(spec.id), spec.id, spec.source_path

    registry = InstanceRegistry()
    spec = registry.get_spec(instance_id)
    return registry.get(spec.id), spec.id, spec.source_path


def _print_result(result: ResearchRunResult, output_path: Path) -> None:
    logger.info("✅ 完整研究流程执行成功！")
    logger.info("📄 报告长度: %s 字符", len(result.final_report))
    logger.info("🗂️ 澄清轮次: %s", len(result.clarifications))
    logger.info("📝 输出路径: %s", output_path)
    logger.info("📅 完成时间: %s", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="运行深度研究框架实例，验证澄清链路与报告输出",
    )
    parser.add_argument(
        "-i",
        "--instance",
        default=DEFAULT_INSTANCE_ID,
        help="实例ID（YAML中的id字段）",
    )
    parser.add_argument(
        "-c",
        "--config-path",
        type=Path,
        help="指定单个YAML配置文件路径，优先于 --instance",
    )
    parser.add_argument(
        "-r",
        "--instances-root",
        type=Path,
        help="自定义实例目录（包含多个YAML文件）",
    )
    parser.add_argument(
        "-t",
        "--topic",
        help="直接指定研究主题（省略则交互输入）",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="自定义Markdown输出文件路径",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=REPO_ROOT / ".env",
        help="加载的环境变量文件路径 (默认: 项目根目录 .env)",
    )
    parser.add_argument(
        "--clarification-responses",
        nargs="*",
        help="预设澄清答案（顺序对应多轮提问），设置后不再交互",
    )
    parser.add_argument(
        "--no-clarification-callback",
        action="store_true",
        help="禁用交互式澄清回调，仅依赖预设或框架自动判定",
    )
    parser.add_argument(
        "--list-instances",
        action="store_true",
        help="列出可用实例后退出，可配合 --instances-root 使用",
    )
    parser.add_argument(
        "--mock-run",
        action="store_true",
        help="使用模拟图执行以避免真实LLM调用，主要用于离线测试。",
    )
    return parser.parse_args(argv)


def _list_instances(instances_root: Optional[Path]) -> None:
    registry = InstanceRegistry(
        root=instances_root.expanduser().resolve() if instances_root else None
    )
    instances = registry.available()
    if not instances:
        logger.warning("未在指定目录中找到任何实例配置。")
        return
    logger.info("📦 可用实例：")
    for item in instances:
        spec = registry.get_spec(item)
        path_display = spec.source_path if spec.source_path else "<unknown>"
        logger.info(" - %s (%s)", spec.id, path_display)


async def main(argv: Optional[Sequence[str]] = None) -> None:
    args = _parse_args(argv)

    env_path = args.env_file.expanduser().resolve()
    if env_path.exists():
        load_environment(env_path)
    else:
        logger.warning("未找到环境变量文件: %s，继续使用系统环境变量。", env_path)

    if args.list_instances:
        _list_instances(args.instances_root)
        return

    instance, effective_id, source_path = _resolve_instance(
        args.instance,
        config_path=args.config_path,
        instances_root=args.instances_root,
    )

    raw_config = instance.build_config()
    config = Configuration.from_runnable_config(
        RunnableConfig(configurable=raw_config.get("configurable", {}))
    )

    _print_configuration(config, effective_id, source_path)

    topic = args.topic or _prompt_topic(DEFAULT_TOPIC)
    logger.info("🎯 研究主题: %s", topic)

    clarification_responses: Optional[Iterable[str]] = None
    clarification_callback = None
    if args.clarification_responses:
        clarification_responses = args.clarification_responses
    elif config.allow_clarification and not args.no_clarification_callback:
        clarification_callback = _interactive_responder

    metadata = instance.metadata if hasattr(instance, "metadata") else {}
    output_path = args.output or _resolve_output_path(metadata if isinstance(metadata, dict) else {})

    try:
        if args.mock_run:
            result = await run_research_session(
                effective_id,
                topic,
                clarification_callback=clarification_callback,
                clarification_responses=clarification_responses,
                output_path=output_path,
                overrides={"enable_instance_logging": True},
                graph=_MockGraph(),
            )
        else:
            result = await run_research_session(
                effective_id,
                topic,
                clarification_callback=clarification_callback,
                clarification_responses=clarification_responses,
                output_path=output_path,
            )
    except ClarificationMissingError as exc:
        logger.warning("运行中断：%s", exc)
        return

    _print_result(result, Path(output_path))


if __name__ == "__main__":
    asyncio.run(main())
