#!/usr/bin/env python3
"""
Generate strict LangGraph instance configs from prepared prompt markdown files.

This script normalizes the prompt blocks and chapter definitions that live under
`prompts_ready_to_USE/*.md`, then emits runnable YAML configs under
`langchain_deep_research/configs/instances/`.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Dict, List, Tuple

import yaml as pyyaml
from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import PreservedScalarString as PSS

try:
    from logging_config import get_logger
except ImportError:  # pragma: no cover - fallback if run standalone
    import logging

    def get_logger(name=None):
        logging.basicConfig(level=logging.INFO)
        return logging.getLogger(name)

logger = get_logger(__name__)

ROOT = Path(__file__).resolve().parents[1]
PROMPT_DIR = ROOT / "prompts_ready_to_USE"
OUTPUT_DIR = ROOT / "langchain_deep_research" / "configs" / "instances"


METADATA: Dict[str, Dict[str, str]] = {
    "临床评价资料-合并": {
        "id": "Clinical Evaluation Dossier",
        "display_name": "临床评价资料",
        "description": "临床数据部分的严控章节实例",
    },
    "产品技术要求-合并": {
        "id": "Product Technical Requirements",
        "display_name": "产品技术要求",
        "description": "产品技术要求章节写作模板",
    },
    "医疗器械使用说明书-合并": {
        "id": "Medical Device IFU",
        "display_name": "医疗器械使用说明书",
        "description": "一次性器械说明书严控写作模板",
    },
    "技术要求章节写作-合并": {
        "id": "Technical Requirements Chapters",
        "display_name": "技术要求章节写作",
        "description": "结构化技术要求章节生成",
    },
    "文献检索和筛选方案-合并": {
        "id": "Literature Search Plan",
        "display_name": "文献检索和筛选方案",
        "description": "临床评价文献检索方案写作",
    },
    "文献检索筛选报告-合并": {
        "id": "Literature Screening Report",
        "display_name": "文献筛选报告",
        "description": "文献筛选报告严控章节",
    },
    "最差情况分析报告-合并": {
        "id": "Worst Case Analysis Report",
        "display_name": "最差情况分析报告",
        "description": "最差情况分析严控写作模板",
    },
    "灭菌工艺验证-合并": {
        "id": "Sterilization Process Validation",
        "display_name": "灭菌工艺验证方案",
        "description": "灭菌工艺验证方案编制",
    },
    "灭菌工艺验证报告-合并": {
        "id": "Sterilization Validation Report",
        "display_name": "灭菌工艺验证报告",
        "description": "灭菌验证报告写作模板",
    },
    "生产工艺流程-合并": {
        "id": "Manufacturing Process Flow",
        "display_name": "生产工艺流程",
        "description": "生产工艺流程规范化写作",
    },
    "用户需求表-合并": {
        "id": "User Needs Specification",
        "display_name": "用户需求表",
        "description": "用户需求收集与写作模板",
    },
    "立项申请书-合并": {
        "id": "Project Initiation Proposal",
        "display_name": "立项申请书",
        "description": "医疗器械立项申请书写作",
    },
    "设计开发计划-合并": {
        "id": "Design Development Plan",
        "display_name": "设计开发计划",
        "description": "设计开发计划严控章节",
    },
    "设计确认报告-合并": {
        "id": "Design Validation Report",
        "display_name": "设计确认报告",
        "description": "设计确认报告章节写作",
    },
    "设计确认方案-合并": {
        "id": "Design Validation Plan",
        "display_name": "设计确认方案",
        "description": "设计确认方案严控模板",
    },
    "设计确认评审记录-合并": {
        "id": "Design Validation Review Minutes",
        "display_name": "设计确认评审记录",
        "description": "设计确认评审记录写作",
    },
    "设计转换报告-合并": {
        "id": "Design Transfer Report",
        "display_name": "设计转换报告",
        "description": "设计转换报告严控章节",
    },
    "货架有效期验证报告-合并": {
        "id": "Shelf Life Validation Report",
        "display_name": "货架有效期验证报告",
        "description": "货架期验证报告模板",
    },
    "货架有效期验证方案-合并": {
        "id": "Shelf Life Validation Plan",
        "display_name": "货架有效期验证方案",
        "description": "货架期验证方案写作",
    },
    "运输验证报告-合并": {
        "id": "Transportation Validation Report",
        "display_name": "运输验证报告",
        "description": "运输验证报告严控章节",
    },
    "运输验证方案-合并": {
        "id": "Transportation Validation Plan",
        "display_name": "运输验证方案",
        "description": "运输验证方案写作",
    },
    "风险管理报告-合并": {
        "id": "Risk Management Report",
        "display_name": "风险管理报告",
        "description": "风险管理报告写作模板",
    },
    "风险管理计划-合并": {
        "id": "Risk Management Plan",
        "display_name": "风险管理计划",
        "description": "风险管理计划写作模板",
    },
}


DEFAULT_ACAD_QUERY_SUFFIX = """\
请输出符合上述要求的 JSON，对象外不要附带额外文字。"""

DEFAULT_ACAD_SELECTION_PROMPT = """\
您是一位严谨专业的医疗器械研究方向博士生导师。
您正在为学术研究报告中的学术论文排序。

研究简介：
{brief}

您将收到 {chunk_size} 篇候选论文，这些论文由唯一 ID 标识。选择与主题最相关、最权威、对研究简报最有帮助的 ID。强调高质量的文献、（2015 年后）（如有）以及对摘要所要求的补充方面的覆盖。
如果经典文献能提供基础性见解，也可以接受。
如果所有文献质量都不高，则选择其中最相关的几个，适当放宽标准。
最重要的，确保您的学生有文献可参考，并不是所有问题都有直接解答，能够侧面印证/暗示也是好的。

- 您只输出符合JSON格式的键值对，您的输出不应包含任何多余的代码块标识符、HTML标签、中文标点符号、或解释性文字。
- 不得使用markdown。
- 所有 ID 必须来自候选列表。
- 以下是一个输出示例：

{{"keep_indices": ["id1", "id2"]}}"""


BASE_TEMPLATE = {
    "id": "",
    "display_name": "",
    "description": "",
    "tags": ["gemini", "proxy", "rag", "strict"],
    "prompt": {"system": "", "sections": [], "ensure_clarification": True},
    "config": {
        "runtime": {
            "allow_clarification": True,
            "enable_instance_logging": True,
            "max_structured_output_retries": 4,
            "max_concurrent_research_units": 5,
            "max_researcher_iterations": 5,
            "max_react_tool_calls": 10,
            "min_research_notes_chars": 2000,
            "min_note_entries": 5,
            "max_sparse_research_retries": 2,
        },
        "models": {
            "summarization": {
                "model": "openai:gemini-2.5-flash",
                "max_tokens": 20000,
            },
            "research": {"model": "openai:gemini-2.5-flash", "max_tokens": 20000},
            "compression": {"model": "openai:gemini-2.5-flash", "max_tokens": 30000},
            "final_report": {"model": "openai:gemini-2.5-flash", "max_tokens": 30000},
        },
        "search": {"api": "tavily"},
        "rag": {
            "enabled": True,
            "data_path": "./data",
            "embedding_provider": "openai",
            "embedding_model": "text-embedding-3-large",
            "embedding_api_base": "${OPENAI_API_BASE:https://xiaoai.plus/v1}",
            "embedding_dimensions": 3072,
            "active_collections": ["知识库最终版，已检查.txt", "指导原则未废止.txt", "test_txt.txt"],
            "retrieval": {
                "default_top_k": 8,
                "similarity_threshold": 0.5,
                "max_content_length": 3500,
                "include_metadata": True,
                "use_hybrid": True,
                "hybrid_bm25_expansion": 2,
                "enable_reranker": True,
                "reranker_endpoint": "${BGE_RERANKER_ENDPOINT:http://localhost:9000/rerank}",
                "reranker_timeout": "${BGE_RERANKER_TIMEOUT:2.0}",
                "reranker_max_candidates": 40,
            },
            "nodes": {
                "clarify_with_user": {
                    "enabled": False,
                    "description": "澄清阶段只面向用户提问，不触发知识库。",
                },
                "write_research_brief": {
                    "enabled": True,
                    "collections": ["知识库最终版，已检查.txt"],
                    "top_k": 3,
                    "similarity_threshold": 0.45,
                    "include_metadata": False,
                    "description": "在撰写研究简报前读取核心成功案例。",
                },
                "supervisor": {
                    "enabled": True,
                    "collections": ["知识库最终版，已检查.txt", "指导原则未废止.txt"],
                    "top_k": 4,
                    "similarity_threshold": 0.4,
                    "description": "研究总监在规划子任务时需要依赖成功策略。",
                },
                "researcher": {
                    "enabled": True,
                    "collections": ["知识库最终版，已检查.txt", "指导原则未废止.txt", "test_txt.txt"],
                    "top_k": 8,
                    "similarity_threshold": 0.35,
                    "description": "研究节点保留对所有集合的访问权，维持现有行为。",
                },
                "final_report_generation": {
                    "enabled": True,
                    "collections": ["指导原则未废止.txt", "test_txt.txt"],
                    "top_k": 6,
                    "similarity_threshold": 0.42,
                    "description": "写作节点偏向最终结论与执行材料。",
                },
            },
        },
        "tools": {
            "forward_semantic": {
                "enabled": True,
                "base_url": "${FORWARD_SEMANTIC_API_BASE:https://lifuai.com/api/v1}",
                "api_key": "env:FORWARD_SEMANTIC_API_KEY",
                "max_results": 300,
                "rate_limit_seconds": 3.0,
                "fields": "title,authors,year,abstract,citationCount,venue,openAccessPdf",
                "recommendations_enabled": True,
                "recommendation_limit": 20,
                "endpoint_path": "/graph/v1/paper/search",
                "http_method": "GET",
            },
            "pubmed": {"enabled": True},
            "arxiv": {"enabled": True},
            "semantic_scholar": {"enabled": False},
        },
        "pipeline": {
            "enable_academic_researcher": True,
            "academic_max_queries": 2,
            "academic_pipeline_max_runs": 2,
            "academic_batch_size": 40,
        },
        "final_report": {"mode": "strict", "sections": []},
    },
    "extra": {
        "output_filename": "complete_research_framework_result.md",
        "summary": [
            "RAG集合: 知识库最终版，已检查.txt, 指导原则未废止.txt, test_txt.txt",
            "嵌入模型: text-embedding-3-large",
            "Forward Semantic: 已启用",
            "Forward Semantic最大条数: 300",
            "搜索API: tavily",
            "实例模式: 严控章节模版",
        ],
    },
    "prompts": {},
}


NUMERAL_TO_KEY = {
    "一": "clarify_with_user_instructions",
    "二": "transform_messages_into_research_topic_prompt",
    "三": "lead_researcher_prompt",
    "四": "research_system_prompt",
    "五": "compress_research_system_prompt",
    "六": "summarize_webpage_prompt",
    "七": "academic_query_plan_prompt",
}


def preserve(text: str) -> PSS:
    cleaned = text.strip("\n")
    if not cleaned:
        return PSS("")
    if not cleaned.endswith("\n"):
        cleaned += "\n"
    return PSS(cleaned)


def _detect_indent(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return re.match(r"\s*", line).group(0)
    return ""


def _info_block(indent: str) -> str:
    block_lines = [
        f"{indent}## 可用信息",
        "",
        f"{indent}- **研究摘要：**",
        f"{indent}<research_brief>",
        f"{indent}{{research_brief}}",
        f"{indent}</research_brief>",
        "",
        f"{indent}- **沟通记录：**",
        f"{indent}<messages>",
        f"{indent}{{messages}}",
        f"{indent}</messages>",
        "",
        f"{indent}- **研究资料：**",
        f"{indent}<findings>",
        f"{indent}{{findings}}",
        f"{indent}</findings>",
        "",
        f"{indent}- **来源目录：**",
        f"{indent}<source_catalog>",
        f"{indent}{{source_catalog}}",
        f"{indent}</source_catalog>",
        "",
        f"{indent}- **已完成章节参考：**",
        f"{indent}<written_sections>",
        f"{indent}{{written_sections}}",
        f"{indent}</written_sections>",
        "",
    ]
    return "\n".join(block_lines)


def _written_sections_snippet(indent: str) -> str:
    lines = [
        "",
        f"{indent}- **已完成章节参考：**",
        f"{indent}<written_sections>",
        f"{indent}{{written_sections}}",
        f"{indent}</written_sections>",
        "",
    ]
    return "\n".join(lines)


def ensure_section_prompt(text: str) -> str:
    indent = _detect_indent(text)
    core_tags = ("<research_brief>", "<messages>", "<findings>", "<source_catalog>")
    needs_core = any(tag not in text for tag in core_tags)
    if needs_core:
        block = _info_block(indent)
        stripped = text.lstrip("\n")
        text = f"{block}{stripped}"
    elif "<written_sections>" not in text:
        snippet = _written_sections_snippet(indent)
        lowered = text.lower()
        tag = "</source_catalog>"
        idx = lowered.find(tag)
        if idx != -1:
            idx_end = idx + len(tag)
            text = text[:idx_end] + snippet + text[idx_end:]
        else:
            text = text + snippet
    return text


def normalize_sections(sections: List[Dict]) -> List[Dict]:
    normalized = []
    for section in sections:
        try:
            min_chars = int(section.get("min_characters", 0))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid min_characters in section {section.get('key')}") from exc
        normalized.append(
            {
                "key": section["key"],
                "title": section["title"],
                "objectives": section.get("objectives", ""),
                "min_characters": min_chars,
                "prompt": preserve(ensure_section_prompt(section["prompt"])),
            }
        )
    return normalized


def parse_yaml_blocks(text: str, label: str) -> Tuple[Dict[str, str], List[Dict], str | None]:
    docs: List[Dict] = []
    loader = pyyaml.safe_load_all(text)
    try:
        for doc in loader:
            docs.append(doc)
    except pyyaml.YAMLError:
        if not docs:
            raise
    merged: Dict[str, str] = {}
    sections: List[Dict] = []
    for doc in docs:
        if not doc:
            continue
        if isinstance(doc, list):
            sections.extend(doc)
            continue
        for key, value in doc.items():
            if key == "sections":
                sections.extend(value or [])
            else:
                merged[key] = value
    prompts = {}
    for key in NUMERAL_TO_KEY.values():
        if key not in merged:
            raise ValueError(f"Missing required prompt '{key}' in {label}")
        prompts[key] = merged[key]
    strict_prompt = merged.get("strict_section_source_allocation_prompt")
    prompts["summarize_webpage_prompt"] = merged["summarize_webpage_prompt"]
    prompts["academic_query_plan_prompt"] = merged["academic_query_plan_prompt"]
    return prompts, sections, strict_prompt


def extract_section_blocks(text: str) -> List[Tuple[str, int, int]]:
    fenced = [
        (m.group(1), m.start(), m.end())
        for m in re.finditer(r"```ya?ml\s*(sections:\n.*?)(?:```)", text, flags=re.S | re.I)
    ]
    if fenced:
        return fenced
    return [
        (m.group(1), m.start(1), m.end())
        for m in re.finditer(r"(sections:\n.*?)(?:\n---\n|\Z)", text, flags=re.S)
    ]


def parse_markdown_sections(text: str, label: str) -> List[Dict]:
    blocks = extract_section_blocks(text)
    sections: List[Dict] = []
    for idx, (block, _start, end) in enumerate(blocks):
        parsed = pyyaml.safe_load(block)
        block_sections = parsed.get("sections", [])
        next_start = blocks[idx + 1][1] if idx + 1 < len(blocks) else len(text)
        prompt_region = text[end:next_start]
        prompt_text = prompt_region.strip()
        heading = re.search(r"###[^\n]*提示词[^\n]*\n", prompt_region)
        if heading:
            prompt_text = prompt_region[heading.end():next_start].strip()
        elif prompt_text.startswith("###"):
            prompt_text = prompt_text.split("\n", 1)[1].strip()
        for sec in block_sections:
            sec_copy = dict(sec)
            if not sec_copy.get("prompt"):
                if not prompt_text:
                    raise ValueError(f"Missing prompt text for section {sec_copy.get('title')} in {label}")
                sec_copy["prompt"] = prompt_text
            sections.append(sec_copy)
    if not sections:
        raise ValueError(f"No chapter sections parsed for {label}")
    return sections


def parse_markdown_prompt(text: str, label: str) -> Tuple[Dict[str, str], List[Dict]]:
    first_sections = text.find("\nsections:")
    if first_sections == -1:
        raise ValueError(f"No sections block found in {label}")
    prompt_area = text[:first_sections]
    matches = list(re.finditer(r"^## ([一二三四五六七])[^\n]*\n", prompt_area, flags=re.MULTILINE))
    if len(matches) < 7:
        raise ValueError(f"Unexpected prompt blocks in {label}")
    prompts: Dict[str, str] = {}
    for idx, match in enumerate(matches[:7]):
        numeral = match.group(1)
        key = NUMERAL_TO_KEY[numeral]
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches[:7]) else len(prompt_area)
        prompts[key] = prompt_area[start:end].strip()
    sections = parse_markdown_sections(text[first_sections:], label)
    return prompts, sections


def build_strict_prompt(display_name: str, sections: List[Dict]) -> str:
    lines = []
    for idx, section in enumerate(sections, 1):
        summary = section.get("objectives", "").strip()
        lines.append(f"    - {idx}. [{section['key']}] {section['title']}：{summary}")
    return (
        f"你是一位医疗器械研究写作的审稿导师，负责《{display_name}》严控章节的证据引用配置。\n\n"
        "可用信息如下：\n\n"
        "- 研究摘要：\n\n"
        "<research_brief>\n"
        "{research_brief}\n"
        "</research_brief>\n\n"
        "- 沟通记录：\n\n"
        "<messages>\n"
        "{messages}\n"
        "</messages>\n\n"
        "- 研究笔记：\n\n"
        "<findings>\n"
        "{findings}\n"
        "</findings>\n\n"
        "- 来源目录：\n\n"
        "<source_catalog>\n"
        "{source_catalog}\n"
        "</source_catalog>\n\n"
        "- 大纲章节列表：\n"
        + "\n".join(lines)
        + "\n\n"
        "工作要求：\n"
        "1. 仅使用来源目录中的编号（如[1]、[3]、[KB2]）。\n"
        "2. 每个章节如有充分支撑应至少分配一个来源；确实缺少证据时可留空数组。\n"
        "3. 避免机械地把同一来源分配给所有章节，保持引用的针对性。\n"
        "4. 法规/标准导向章节优先分配法规类来源，数据分析章节优先分配临床或试验证据。\n"
        "5. 输出必须是合法 JSON，禁止附加任何解释或 Markdown。\n\n"
        "JSON结构示例：\n"
        "{\n"
        '  "sections": [\n'
        '    {"key": "section_key", "title": "章节名称", "required_source_ids": ["1", "KB3"]}\n'
        "  ]\n"
        "}"
    )


def build_instance(meta: Dict[str, str], prompts: Dict[str, str], sections: List[Dict], strict_prompt: str | None) -> Dict:
    instance = copy.deepcopy(BASE_TEMPLATE)
    instance["id"] = meta["id"]
    instance["display_name"] = meta["display_name"]
    instance["description"] = meta["description"]
    instance["config"]["final_report"]["sections"] = normalize_sections(sections)
    prompts_map = {
        "clarify_with_user_instructions": preserve(prompts["clarify_with_user_instructions"]),
        "transform_messages_into_research_topic_prompt": preserve(
            prompts["transform_messages_into_research_topic_prompt"]
        ),
        "lead_researcher_prompt": preserve(prompts["lead_researcher_prompt"]),
        "research_system_prompt": preserve(prompts["research_system_prompt"]),
        "compress_research_system_prompt": preserve(prompts["compress_research_system_prompt"]),
        "strict_section_source_allocation_prompt": preserve(
            strict_prompt
            if strict_prompt
            else build_strict_prompt(meta["display_name"], sections)
        ),
        "summarize_webpage_prompt": preserve(prompts["summarize_webpage_prompt"]),
        "academic_query_plan_prompt": preserve(prompts["academic_query_plan_prompt"]),
        "academic_query_plan_suffix": preserve(DEFAULT_ACAD_QUERY_SUFFIX),
        "academic_selection_system_prompt": preserve(DEFAULT_ACAD_SELECTION_PROMPT),
    }
    instance["prompts"] = prompts_map
    return instance


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    yaml_dumper = YAML()
    yaml_dumper.indent(mapping=2, sequence=4, offset=2)
    yaml_dumper.width = 1000
    for path in sorted(PROMPT_DIR.glob("*.md")):
        meta = METADATA.get(path.stem)
        if not meta:
            raise SystemExit(f"No metadata configured for {path.stem}")
        content = path.read_text(encoding="utf-8-sig")
        stripped = content.lstrip()
        if stripped.startswith("#"):
            prompts, sections = parse_markdown_prompt(content, path.name)
            strict_prompt = None
        else:
            boundary_match = re.search(r"(?m)^([^\s].*：|#)", content)
            yaml_chunk = content
            markdown_chunk = ""
            if boundary_match:
                yaml_chunk = content[: boundary_match.start()]
                markdown_chunk = content[boundary_match.start() :]
            prompts, sections, strict_prompt = parse_yaml_blocks(yaml_chunk, path.name)
            if not sections:
                sections = parse_markdown_sections(markdown_chunk if markdown_chunk else content, path.name)
        instance = build_instance(meta, prompts, sections, strict_prompt)
        out_path = OUTPUT_DIR / f"{meta['id']}.yaml"
        with out_path.open("w", encoding="utf-8") as fh:
            yaml_dumper.dump(instance, fh)
        logger.info("Wrote %s", out_path.relative_to(ROOT))


if __name__ == "__main__":
    main()
