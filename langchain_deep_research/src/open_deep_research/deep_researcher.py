import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Literal, Sequence, Optional, List, Dict, Any, Mapping

from langchain.chat_models import init_chat_model
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, ToolMessage, get_buffer_string, filter_messages
from langchain_core.runnables import RunnableConfig
from langgraph.graph import START, END, StateGraph
from langgraph.types import Command
from pydantic import BaseModel, Field, ValidationError
from open_deep_research.configuration import (
    Configuration, 
)
from open_deep_research.state import (
    AgentState,
    SupervisorState,
    ResearcherState,
    ClarifyWithUser,
    ResearchQuestion,
    ConductResearch,
    ResearchComplete,
    ReportOutline,
    ReportOutlineSection,
    ReportSectionContinuation,
    OutlinePlan,
    OutlineCollectionResult,
    OutlineConfirmationResult,
    ResearchBriefConfirmationResult,
)
from open_deep_research.prompts import get_prompt
from open_deep_research.utils import (
    get_today_str,
    is_token_limit_exceeded,
    get_model_token_limit,
    get_all_tools,
    openai_websearch_called,
    anthropic_websearch_called,
    remove_up_to_last_ai_message,
    get_api_key_for_model,
    get_notes_from_tool_calls,
    get_model_config_for_init_chat_model,
    is_html_error_page,
    extract_source_catalog,
    SourceCatalog,
    log_event,
)
from open_deep_research.rag_tool import RAGRetrievalError
from open_deep_research.rag_service import build_node_knowledge_block
from tool_extra import create_forward_semantic_tool

# Initialize a configurable model that we will use throughout the agent
configurable_model = init_chat_model(
    configurable_fields=("model", "max_tokens", "api_key"),
)


MODEL_FALLBACK_SEQUENCE: list[tuple[str, str]] = [
    ("openai:gemini-2.5-flash", "Primary Gemini flash model"),
    ("openai:gemini-2.0-flash", "Fallback when flash is unavailable or overloaded"),
    ("openai:gemini-2.5-flash-lite", "Compact fallback for tighter limits"),
]

RETRIABLE_ERROR_HINTS = (
    "rate limit",
    "429",
    "timeout",
    "temporarily unavailable",
    "overloaded",
    "try again",
)

MAX_MODEL_ATTEMPTS = 2
MAX_OUTLINE_ATTEMPTS = 3
MAX_SECTION_ATTEMPTS = 3


def _latest_human_text(messages: Sequence) -> str:
    """Extract the most recent human-authored text content."""
    for message in reversed(messages or []):
        if isinstance(message, HumanMessage):
            content = getattr(message, "content", "")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                parts: list[str] = []
                for item in content:
                    parts.append(item.get("text", "") if isinstance(item, dict) else str(item))
                combined = "".join(parts)
                if combined:
                    return combined
    return ""


class OutlineGenerationError(RuntimeError):
    """Raised when the outline creation model cannot return a valid outline."""


class SectionGenerationError(RuntimeError):
    """Raised when an individual section fails to generate after retries."""


class ReportSynthesisError(RuntimeError):
    """Raised when the combined report synthesis step fails irrevocably."""


class InsufficientEvidenceError(RuntimeError):
    """Raised when the research phase cannot gather enough evidence to continue."""


def _build_model_fallback_plan(preferred_model: str) -> list[tuple[str, str]]:
    """Return an ordered list of (model, reason) pairs for retrying final report generation."""

    plan: list[tuple[str, str]] = []
    seen: set[str] = set()

    if preferred_model:
        plan.append((preferred_model, "Preferred model from configuration"))
        seen.add(preferred_model)

    for model, reason in MODEL_FALLBACK_SEQUENCE:
        if model not in seen:
            plan.append((model, reason))
            seen.add(model)
    return plan


def should_retry_with_different_model(error: Exception, current_model: str) -> tuple[bool, str]:
    """Determine whether an error warrants switching to a fallback model."""

    message = str(error).lower()
    retriable = any(hint in message for hint in RETRIABLE_ERROR_HINTS)
    if not retriable:
        return False, current_model

    plan = _build_model_fallback_plan(current_model)
    models = [model for model, _reason in plan]
    try:
        index = models.index(current_model)
    except ValueError:
        return False, current_model

    if index + 1 < len(models):
        return True, models[index + 1]
    return False, current_model


KB_CITATION_BLOCK_PATTERN = re.compile(r"\[(?P<inner>[^\]]*KB[^\]]*)\]")
KB_MARKER_PATTERN = re.compile(r"\[KB\d+\]")
SOURCE_NOTE_PATTERN = re.compile(r"\[Source[^\]]*\]", re.IGNORECASE)
FINDINGS_BACKTICK_PATTERN = re.compile(r"Findings\s*`([^`]+)`", re.IGNORECASE)


class _SafeFormatDict(dict):
    """Allow missing keys when formatting user-provided prompt templates."""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _format_prompt_template(template: str, context: Dict[str, Any]) -> str:
    """Format a prompt template while preserving unknown placeholders."""

    return template.format_map(_SafeFormatDict(context))


def _character_count(value: str) -> int:
    """Lightweight character count used for continuation heuristics."""

    return len((value or "").strip())


def _outline_to_summary(outline: OutlinePlan | None) -> str:
    """Return a human-readable outline summary."""

    if not outline or not outline.sections:
        return "（尚未提供章节结构）"

    lines: list[str] = []
    for index, section in enumerate(outline.sections, start=1):
        title = section.title or f"章节 {index}"
        key = section.key or f"section_{index}"
        lines.append(f"{index}. {title} ({key})")
        details: list[str] = []
        if section.instructions:
            details.append(section.instructions.strip())
        if section.min_characters:
            details.append(f"最少字数：{section.min_characters}")
        if section.prompt_template:
            details.append("自定义写作提示已设置")
        if section.continuation_prompts:
            details.append(f"续写提示 {len(section.continuation_prompts)} 个")
        if details:
            lines.append("   - " + "；".join(details))
    if outline.notes:
        lines.append(f"附加说明：{outline.notes}")
    return "\n".join(lines)


def _sanitize_section_key(value: str, fallback: str) -> str:
    """Return a slug-like key while preserving basic unicode characters."""

    candidate = re.sub(r"\s+", "_", str(value or "").strip())
    candidate = candidate.strip("_")
    return candidate or fallback


def _outline_to_report_sections(
    outline: OutlinePlan,
    configurable: Configuration,
) -> list[ReportOutlineSection]:
    """Convert a user-defined outline into report sections."""

    if not outline or not outline.sections:
        return []

    custom_cfg = configurable.custom_outline
    default_prompt = custom_cfg.default_section_prompt
    sections: list[ReportOutlineSection] = []
    for spec in outline.sections:
        prompt_template = spec.prompt_template or default_prompt
        continuations = [
            ReportSectionContinuation(prompt_template=item, min_characters=None)
            for item in (spec.continuation_prompts or [])
            if item
        ]
        sections.append(
            ReportOutlineSection(
                key=spec.key or "",
                title=spec.title or spec.key or "未命名章节",
                objectives=spec.instructions or "",
                required_source_ids=[],
                prompt_template=prompt_template,
                min_characters=spec.min_characters,
                continuations=continuations,
            )
        )
    return sections


def _coerce_outline_plan(value: Any) -> OutlinePlan | None:
    """Convert serialized outline payloads back into OutlinePlan instances."""

    if value is None:
        return None
    if isinstance(value, OutlinePlan):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return None
        return _coerce_outline_plan(parsed)
    if isinstance(value, Mapping):
        try:
            return OutlinePlan.model_validate(value)
        except ValidationError:
            return None
    return None


def _build_user_outline(state: AgentState, configurable: Configuration) -> ReportOutline | None:
    """Build a ReportOutline from user-confirmed outline data."""

    outline = _coerce_outline_plan(state.get("user_outline"))
    if outline is None:
        return None
    sections = _outline_to_report_sections(outline, configurable)
    if not sections:
        return None
    return ReportOutline(sections=sections)


def _parse_json_response(raw_content: Any) -> Dict[str, Any]:
    if isinstance(raw_content, list):
        raw_content = "".join(str(part) for part in raw_content)
    text = str(raw_content).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[0].startswith("```"):
            text = "\n".join(lines[1:-1]).strip()
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:].strip()
    return json.loads(text)


def _normalize_outline_payload(payload: Any) -> Dict[str, Any]:
    """Coerce outline collection payloads into a consistent shape before validation."""

    if not isinstance(payload, dict):
        raise ValueError("Outline payload必须是JSON对象。")

    normalized: Dict[str, Any] = dict(payload)

    # Ensure boolean flag is always present.
    needs_clarification = normalized.get("needs_clarification", False)
    if isinstance(needs_clarification, str):
        needs_clarification = needs_clarification.strip().lower() in {"true", "1", "yes"}
    normalized["needs_clarification"] = bool(needs_clarification)

    # Guarantee the clarification prompt is a string (allowing empty).
    clarification_prompt = normalized.get("clarification_prompt")
    if clarification_prompt is None:
        normalized["clarification_prompt"] = ""
    elif not isinstance(clarification_prompt, str):
        normalized["clarification_prompt"] = str(clarification_prompt)
    else:
        normalized["clarification_prompt"] = clarification_prompt.strip()

    outline = normalized.get("outline")
    if outline in (None, "", []):
        normalized["outline"] = None
        return normalized

    if isinstance(outline, list):
        outline = {"sections": outline, "notes": None}
    elif isinstance(outline, str):
        outline = {
            "sections": [
                {
                    "key": "",
                    "title": outline,
                    "instructions": outline,
                }
            ],
            "notes": None,
        }
    elif not isinstance(outline, dict):
        raise ValueError("outline 字段必须是对象或数组。")

    outline_dict: Dict[str, Any] = dict(outline)
    sections = outline_dict.get("sections")
    if not isinstance(sections, list):
        section_candidates: list[Dict[str, Any]] = []
        removal_keys: list[str] = []
        for key, value in outline_dict.items():
            normalized_key = str(key).strip().lower()
            if normalized_key == "sections":
                continue
            if normalized_key.startswith("sections"):
                removal_keys.append(key)
                if isinstance(value, Mapping):
                    section_candidates.append(dict(value))
                elif isinstance(value, list):
                    for item in value:
                        if isinstance(item, Mapping):
                            section_candidates.append(dict(item))
                        elif isinstance(item, str) and item.strip():
                            section_candidates.append(
                                {"key": "", "title": item, "instructions": item}
                            )
                elif isinstance(value, str) and value.strip():
                    section_candidates.append(
                        {"key": "", "title": value, "instructions": value}
                    )
        for key in removal_keys:
            outline_dict.pop(key, None)
        if section_candidates:
            sections = section_candidates
        elif isinstance(outline_dict.get("outline"), list):
            # Some models might nest sections directly inside outline as a list.
            sections = list(outline_dict["outline"])
    normalized_sections: list[Dict[str, Any]] = []

    if isinstance(sections, list):
        for item in sections:
            if not isinstance(item, dict):
                # If the model returns a plain string, wrap it.
                if isinstance(item, str):
                    entry = {"key": "", "title": item, "instructions": item}
                    normalized_sections.append(entry)
                continue

            section = dict(item)
            key = section.get("key")
            if key is None:
                key = ""
            section["key"] = str(key)

            title = section.get("title")
            section["title"] = str(title or "").strip()

            instructions = section.get("instructions")
            section["instructions"] = str(instructions or "").strip()

            prompt_template = section.get("prompt_template")
            if prompt_template in ("", None):
                section["prompt_template"] = None
            else:
                section["prompt_template"] = str(prompt_template)

            continuation_prompts = section.get("continuation_prompts")
            if continuation_prompts is None:
                section["continuation_prompts"] = []
            elif isinstance(continuation_prompts, list):
                section["continuation_prompts"] = [
                    str(value).strip()
                    for value in continuation_prompts
                    if str(value).strip()
                ]
            else:
                section["continuation_prompts"] = [str(continuation_prompts)]

            min_chars = section.get("min_characters")
            if isinstance(min_chars, str):
                stripped = min_chars.strip()
                section["min_characters"] = int(stripped) if stripped.isdigit() else None
            elif isinstance(min_chars, (int, float)):
                section["min_characters"] = int(min_chars)
            else:
                section["min_characters"] = None

            normalized_sections.append(section)
    else:
        normalized_sections = []

    outline_dict["sections"] = normalized_sections

    notes = outline_dict.get("notes")
    if notes in (None, ""):
        outline_dict["notes"] = None
    else:
        outline_dict["notes"] = str(notes)

    normalized["outline"] = outline_dict
    return normalized


def _prepare_outline_for_storage(outline: OutlinePlan) -> OutlinePlan:
    """Fill in missing defaults and ensure unique section keys."""

    if not outline or not outline.sections:
        return outline

    used_keys: set[str] = set()
    for index, section in enumerate(outline.sections, start=1):
        base_key = section.key or section.title or f"section_{index}"
        normalized_key = _sanitize_section_key(base_key, f"section_{index}")
        if normalized_key in used_keys:
            suffix = 2
            while f"{normalized_key}_{suffix}" in used_keys:
                suffix += 1
            normalized_key = f"{normalized_key}_{suffix}"
        used_keys.add(normalized_key)
        section.key = normalized_key
        section.title = section.title or f"章节 {index}"
        section.instructions = section.instructions or ""
        if section.prompt_template == "":
            section.prompt_template = None
        section.continuation_prompts = section.continuation_prompts or []
    return outline


class AcademicQueryItem(BaseModel):
    query: str
    year: Optional[str] = None
    rationale: Optional[str] = None


class AcademicQueryPlan(BaseModel):
    queries: list[AcademicQueryItem] = Field(default_factory=list, max_items=3)


class AcademicSelection(BaseModel):
    keep_indices: list[str] = Field(default_factory=list, max_items=40)


@dataclass
class AcademicPipelineResult:
    raw_notes: list[str]
    notes: list[str]
    selected_papers: list[dict]
    executed_queries: list[AcademicQueryItem]


def _chunk_list(items: list, size: int) -> list[list]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _truncate_text(value: str, max_chars: int = 600) -> str:
    value = value or ""
    if len(value) <= max_chars:
        return value
    return value[: max_chars - 3] + "..."


async def run_academic_pipeline(
    configurable: Configuration,
    config: RunnableConfig,
    research_brief: str,
) -> AcademicPipelineResult:
    if not configurable.enable_forward_semantic_tool:
        raise RuntimeError("Academic pipeline requires enable_forward_semantic_tool=True")

    brief = (research_brief or "").strip()
    if not brief:
        brief = "Perform an academic literature review on the user's topic."

    forward_tool = create_forward_semantic_tool(configurable)

    planner_model_config = get_model_config_for_init_chat_model(
        configurable.research_model,
        configurable.research_model_max_tokens,
        config,
        ["langsmith:nostream"],
    )
    planner_model = (
        configurable_model.with_config(planner_model_config)
        .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
    )

    planner_context = {
        "max_queries": configurable.academic_max_queries,
        "research_brief": brief,
        "brief": brief,
    }
    planner_template = get_prompt("academic_query_plan_prompt", configurable)
    planner_prompt = _format_prompt_template(planner_template, planner_context)
    if "{research_brief}" not in planner_template and "{brief}" not in planner_template:
        if planner_prompt and not planner_prompt.endswith("\n"):
            planner_prompt += "\n"
        planner_prompt += brief
    planner_suffix_template = get_prompt("academic_query_plan_suffix", configurable)
    planner_prompt += _format_prompt_template(planner_suffix_template, planner_context)

    async def _invoke_json_model(model, messages, label: str) -> Dict:
        response = await model.ainvoke(messages)
        raw_content = getattr(response, "content", response)
        if isinstance(raw_content, list):
            raw_content = "".join(
                part.get("text", "") if isinstance(part, dict) else str(part) for part in raw_content
            )
        if not isinstance(raw_content, str):
            raw_content = str(raw_content)
        stripped = raw_content.strip()
        if stripped.startswith("```") and stripped.endswith("```"):
            inner_lines = stripped.splitlines()
            if len(inner_lines) >= 2:
                inner_lines = inner_lines[1:-1]
                raw_content = "\n".join(inner_lines)
        try:
            return json.loads(raw_content)
        except Exception as exc:  # noqa: BLE001
            log_event(configurable, f"⚠️ Failed to parse JSON for {label}: {exc}. Raw snippet: {raw_content[:200]}", logging.WARNING)
            return {}

    try:
        plan_payload = await _invoke_json_model(
            planner_model,
            [HumanMessage(content=planner_prompt)],
            "academic planner",
        )
        if isinstance(plan_payload, list):
            plan_payload = {"queries": plan_payload}
        planned_queries = []
        for entry in plan_payload.get("queries", [])[: configurable.academic_max_queries]:
            if isinstance(entry, dict):
                query_text = entry.get("query", "").strip()
                if query_text:
                    planned_queries.append(
                        AcademicQueryItem(
                            query=query_text,
                            year=entry.get("year"),
                            rationale=entry.get("rationale"),
                        )
                    )
    except Exception as exc:  # noqa: BLE001
        log_event(configurable, f"⚠️ Academic query planner failed: {exc}", logging.WARNING)
        planned_queries = []

    if not planned_queries:
        fallback_query = brief[:200]
        planned_queries = [AcademicQueryItem(query=fallback_query)]

    planned_queries = planned_queries[: configurable.academic_max_queries]
    log_event(configurable, f"🧭 Academic planner queries: {[item.query for item in planned_queries]}")

    all_papers: List[Dict] = []
    executed_queries: List[AcademicQueryItem] = []

    for idx, query_item in enumerate(planned_queries):
        try:
            papers = await forward_tool.search(
                query=query_item.query,
                max_results=configurable.academic_batch_size,
                year=query_item.year,
            )
        except Exception as exc:  # noqa: BLE001
            log_event(configurable, f"⚠️ Academic search failed for '{query_item.query}': {exc}", logging.WARNING)
            continue

        executed_queries.append(query_item)
        log_event(
            configurable,
            f"🔎 Academic search executing query '{query_item.query}' (year={query_item.year})",
        )

        for paper_idx, paper in enumerate(papers or []):
            uid = f"Q{idx + 1}-{paper_idx + 1}"
            abstract = paper.get("abstract") or ""
            external_ids = paper.get("externalIds") or {}
            doi = external_ids.get("DOI") if isinstance(external_ids, dict) else None
            primary_url = paper.get("url")
            if not primary_url:
                open_access = paper.get("openAccessPdf")
                if isinstance(open_access, dict):
                    primary_url = open_access.get("url")
            authors = []
            for author in paper.get("authors", []) or []:
                if isinstance(author, dict):
                    name = author.get("name")
                    if name:
                        authors.append(name)
                elif isinstance(author, str):
                    author_name = author.strip()
                    if author_name:
                        authors.append(author_name)
            all_papers.append(
                {
                    "uid": uid,
                    "query": query_item.query,
                    "year_filter": query_item.year,
                    "title": paper.get("title") or "Untitled Paper",
                    "abstract": abstract,
                    "year": paper.get("year"),
                    "venue": paper.get("venue"),
                    "citation_count": paper.get("citationCount"),
                    "authors": authors,
                    "url": primary_url,
                    "paper_id": paper.get("paperId") or doi or uid,
                    "doi": doi,
                    "score": paper.get("score") or paper.get("relevanceScore"),
                }
            )

    if not all_papers:
        summary_note = "Academic sources selected: none"
        return AcademicPipelineResult(
            raw_notes=["Search results: \n\nNo academic sources could be retrieved."],
            notes=[summary_note],
            selected_papers=[],
            executed_queries=executed_queries,
        )

    selection_model = (
        configurable_model.with_config(planner_model_config)
        .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
    )

    selected_uids: set[str] = set()
    max_return = max(1, min(15, configurable.academic_batch_size // 2))

    for chunk in _chunk_list(all_papers, configurable.academic_batch_size):
        chunk_size = len(chunk)
        candidate_lines = ["Candidates:"]
        uid_set = {item["uid"] for item in chunk}
        for item in chunk:
            abstract_preview = _truncate_text(item.get("abstract") or "No abstract provided.", 600)
            title_line = f"{item['uid']}: {item['title']} ({item.get('year', 'n.d.')})"
            candidate_lines.append(title_line)
            candidate_lines.append(f"Abstract: {abstract_preview}")
            candidate_lines.append("")
        candidate_payload = "\n".join(candidate_lines)
        system_prompt = get_prompt("academic_selection_system_prompt", configurable).format(
            brief=brief,
            chunk_size=chunk_size,
            max_return=min(max_return, chunk_size),
        )
        try:
            selection_payload = await _invoke_json_model(
                selection_model,
                [
                    SystemMessage(content=system_prompt),
                    HumanMessage(content=candidate_payload),
                ],
                "academic selection",
            )
            if isinstance(selection_payload, list):
                selection_payload = {"keep_indices": selection_payload}
            keep_ids = [idx for idx in selection_payload.get("keep_indices", []) if idx in uid_set]
        except Exception as exc:  # noqa: BLE001
            log_event(configurable, f"⚠️ Academic selection failed: {exc}", logging.WARNING)
            keep_ids = []

        if not keep_ids and chunk:
            keep_ids = [item["uid"] for item in chunk[: min(5, chunk_size)]]

        selected_uids.update(keep_ids)

    selected_papers = [item for item in all_papers if item["uid"] in selected_uids]
    if not selected_papers:
        selected_papers = all_papers[: min(5, len(all_papers))]

    # Deduplicate selected papers by stable identifier to avoid duplicate entries downstream
    deduped: list[dict] = []
    dedup_keys: set[str] = set()
    for item in selected_papers:
        key = item.get("paper_id") or (item.get("title") or item["uid"])
        if key in dedup_keys:
            continue
        dedup_keys.add(key)
        deduped.append(item)
    selected_papers = deduped

    query_note_lines = ["Academic queries executed:"]
    for item in executed_queries:
        year_filter = item.year or "(none)"
        query_note_lines.append(f"- {item.query} [year={year_filter}]")
    summary_note_lines = [
        "Academic pipeline summary:",
        f"- queries_executed: {len(executed_queries)}",
        f"- total_candidates: {len(all_papers)}",
        f"- selected_papers: {len(selected_papers)}",
        "",
        "Selected papers:",
    ]
    for item in selected_papers:
        venue = f", {item['venue']}" if item.get("venue") else ""
        year = item.get("year") or "n.d."
        summary_note_lines.append(
            f"- {item['title']} ({year}{venue}) | uid={item['uid']}"
        )
    notes_payload = ["\n".join(query_note_lines), "\n".join(summary_note_lines)]

    formatted_output = "Search results: \n\n"
    for idx, item in enumerate(selected_papers, start=1):
        formatted_output += f"--- SOURCE {idx}: {item['title']} ({item.get('year', 'n.d.')}) ---\n"
        if item.get("url"):
            formatted_output += f"URL: {item['url']}\n"
        if item.get("doi"):
            formatted_output += f"DOI: {item['doi']}\n"
        if item.get("venue"):
            formatted_output += f"VENUE: {item['venue']}\n"
        if item.get("citation_count") is not None:
            formatted_output += f"CITATIONS: {item['citation_count']}\n"
        if item.get("authors"):
            formatted_output += f"AUTHORS: {', '.join(item['authors'])}\n"
        formatted_output += "SUMMARY:\n"
        formatted_output += (_truncate_text(item.get("abstract") or "No abstract provided.", 1200) or "No abstract provided.")
        formatted_output += "\n\n" + "-" * 80 + "\n"

    log_event(
        configurable,
        f"🎓 Academic pipeline: planned {len(planned_queries)} queries, retrieved {len(all_papers)} papers, selected {len(selected_papers)}",
    )

    return AcademicPipelineResult(
        raw_notes=[formatted_output, "\n".join(query_note_lines), "\n".join(summary_note_lines)],
        notes=notes_payload,
        selected_papers=selected_papers,
        executed_queries=executed_queries,
    )


def _normalize_inline_citations(report_text: str, source_catalog: SourceCatalog) -> str:
    normalized = report_text
    alias_map = getattr(source_catalog, "alias_map", {}) or {}
    max_web_index = len(source_catalog.web_sources)

    def _sanitize_alias_token(value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned.startswith("source"):
            cleaned = cleaned[6:].strip()
        if cleaned.startswith("uid"):
            cleaned = cleaned[3:].lstrip("=: ")
        cleaned = cleaned.strip("[]{}()")
        cleaned = re.sub(r"[^0-9a-z]+", "", cleaned)
        return cleaned

    def _resolve_alias(token: str) -> str | None:
        sanitized = _sanitize_alias_token(token)
        if not sanitized:
            return None
        token_lower = token.strip().lower()
        if token_lower.startswith("kb"):
            digits = re.findall(r"\d+", token_lower)
            if digits:
                return f"KB{int(digits[0])}"
            return "KB1"
        digit_candidates = re.findall(r"\d+", token)
        if digit_candidates:
            for candidate in digit_candidates:
                idx_value = int(candidate)
                if 1 <= idx_value <= max_web_index:
                    return str(idx_value)
        if sanitized in alias_map:
            return str(alias_map[sanitized])
        if sanitized.isdigit():
            idx_value = int(sanitized)
            if 1 <= idx_value <= max_web_index:
                return str(idx_value)
            return None
        for candidate in digit_candidates:
            if candidate in alias_map:
                return str(alias_map[candidate])
        return None

    for idx, source in enumerate(source_catalog.web_sources, start=1):
        if not source.url:
            continue
        url_pattern = re.escape(source.url.rstrip("/"))
        normalized = re.sub(
            rf"\[[^\]]*?\]\({url_pattern}(?:/)?\)",
            f"[{idx}]",
            normalized,
        )
        title = source.title.strip()
        if title:
            title_pattern = re.escape(title)
            normalized = re.sub(
                rf"\[{title_pattern}\]\(https?://[^\s)]+\)",
                f"[{idx}]",
                normalized,
            )

    for kb in source_catalog.knowledge_base_sources:
        collection_pattern = re.escape(kb.collection)
        document_pattern = re.escape(kb.document)
        normalized = re.sub(
            rf"\[RAG-SOURCE:\s*{collection_pattern}\s*\|\s*{document_pattern}\s*\]",
            f"[{kb.identifier}]",
            normalized,
            flags=re.IGNORECASE,
        )


    def simplify_bracket(match: re.Match[str]) -> str:
        inner = match.group("inner")
        parts = [part.strip() for part in inner.split(",")]
        numeric_parts: list[str] = []
        kb_parts: list[str] = []
        carried_parts: list[str] = []
        seen_numeric: set[str] = set()
        seen_kb: set[str] = set()
        changed = False
        for part in parts:
            alias_value = _resolve_alias(part)
            if alias_value:
                changed = True
                if alias_value.startswith("KB"):
                    if alias_value not in seen_kb:
                        kb_parts.append(alias_value)
                        seen_kb.add(alias_value)
                else:
                    if alias_value not in seen_numeric:
                        numeric_parts.append(alias_value)
                        seen_numeric.add(alias_value)
                continue
            candidate = part
            if "_" in candidate:
                prefix = candidate.split("_", 1)[0]
                sanitized_prefix = _resolve_alias(prefix)
                if sanitized_prefix:
                    changed = True
                    if sanitized_prefix.startswith("KB"):
                        if sanitized_prefix not in seen_kb:
                            kb_parts.append(sanitized_prefix)
                            seen_kb.add(sanitized_prefix)
                    else:
                        if sanitized_prefix not in seen_numeric:
                            numeric_parts.append(sanitized_prefix)
                            seen_numeric.add(sanitized_prefix)
                    continue
            if "-" in candidate:
                prefix, _suffix = candidate.split("-", 1)
                prefix_value = _resolve_alias(prefix) or (prefix.strip() if prefix.strip().isdigit() else None)
                if prefix_value:
                    changed = True
                    if prefix_value.startswith("KB"):
                        if prefix_value not in seen_kb:
                            kb_parts.append(prefix_value)
                            seen_kb.add(prefix_value)
                    else:
                        if prefix_value not in seen_numeric:
                            numeric_parts.append(prefix_value)
                            seen_numeric.add(prefix_value)
                    continue
            candidate_stripped = candidate.strip()
            if not candidate_stripped:
                continue
            if re.search(r"\d", candidate_stripped):
                changed = True
                continue
            carried_parts.append(candidate_stripped)
        segments: list[str] = []
        combined_numeric = list(numeric_parts)
        if carried_parts:
            combined_numeric.extend(carried_parts)
        if combined_numeric:
            segments.append("[" + ", ".join(combined_numeric) + "]")
        if kb_parts:
            segments.append("[" + ", ".join(kb_parts) + "]")
        if segments:
            return "".join(segments)
        if changed:
            return ""
        return match.group(0)

    normalized = re.sub(r"\[(?P<inner>[^\]]+)\]", simplify_bracket, normalized)

    normalized = re.sub(r"\[[^\]]+\]\(https?://[^\s)]+\)", "", normalized)
    normalized = re.sub(r"[ \t]{2,}", " ", normalized)
    normalized = re.sub(r"来源\d+\s*[:：]", "", normalized)
    normalized = re.sub(r"\[(KB\d+|\d+)\]\]", r"[\1]", normalized)
    normalized = re.sub(r"(\[[^\]]+\])(?:\s*,?\s*\1)+", r"\1", normalized)
    return normalized


def _normalize_kb_citations(report_text: str, source_catalog: SourceCatalog) -> str:
    """Normalize KB citations to the canonical [KBn] identifiers from the catalog."""

    identifier_by_key: dict[str, str] = {}
    for kb in source_catalog.knowledge_base_sources:
        identifier_by_key[kb.identifier.lower()] = kb.identifier
        doc_key = re.sub(r"\s+", "", kb.document.lower())
        identifier_by_key[doc_key] = kb.identifier

    seq_mapping: dict[str, str] = {}
    next_seq = 1

    def _lookup_identifier(token: str) -> str | None:
        nonlocal next_seq
        stripped = token.strip()
        if not stripped:
            return None
        digits = re.findall(r"KB\s*(\d+)", stripped, flags=re.IGNORECASE)
        if digits:
            identifier = f"KB{int(digits[0])}"
            return identifier
        if stripped.isdigit():
            return None
        normalized = stripped
        if normalized.lower().startswith("kb"):
            normalized = normalized[2:]
        normalized = re.sub(r"[^0-9a-zA-Z一-龥]", "", normalized, flags=re.UNICODE).lower()
        if not normalized:
            return None
        if normalized in identifier_by_key:
            return identifier_by_key[normalized]
        if normalized in seq_mapping:
            return seq_mapping[normalized]
        mapped = f"KB{next_seq}"
        seq_mapping[normalized] = mapped
        next_seq += 1
        return mapped

    def _replacement(match: re.Match[str]) -> str:
        inner = match.group("inner")
        if "KB" not in inner and "kb" not in inner:
            return match.group(0)
        tokens = re.split(r",|;|、|\s", inner)
        normalized: list[str] = []
        seen: set[str] = set()
        for token in tokens:
            identifier = _lookup_identifier(token)
            if not identifier or identifier in seen:
                continue
            seen.add(identifier)
            normalized.append(f"[{identifier}]")
        return "".join(normalized) if normalized else match.group(0)

    return KB_CITATION_BLOCK_PATTERN.sub(_replacement, report_text)


def _strip_unused_kb_citations(text: str, source_catalog: SourceCatalog) -> str:
    if not source_catalog.knowledge_base_sources:
        return KB_MARKER_PATTERN.sub("", text)
    return text


def _format_markdown_report(content: str) -> str:
    lines = content.splitlines()
    formatted: list[str] = []
    last_was_heading = False

    for raw_line in lines:
        line = raw_line.rstrip()
        stripped = line.strip()

        if not stripped:
            if formatted and formatted[-1] != "":
                formatted.append("")
            last_was_heading = False
            continue

        if stripped.startswith("#"):
            if formatted and formatted[-1] != "":
                formatted.append("")
            formatted.append(stripped)
            last_was_heading = True
            continue

        if last_was_heading:
            formatted.append("")
            last_was_heading = False

        formatted.append(stripped)

    result: list[str] = []
    prev_citation = False
    for line in formatted:
        is_citation = bool(re.match(r"\s*\[[^\]]+\]", line))
        if is_citation and prev_citation and result and result[-1] != "":
            result.append("")
        result.append(line)
        prev_citation = is_citation if line.strip() else False

    while result and result[-1] == "":
        result.pop()

    return "\n".join(result) + "\n"


def _build_sources_appendix(source_catalog: SourceCatalog) -> str:
    lines: list[str] = []
    if source_catalog.web_sources:
        lines.append("### Sources")
        for idx, source in enumerate(source_catalog.web_sources, start=1):
            title = source.title.strip() or source.url
            lines.append(f"[{idx}] {title}: {source.url}")
    if source_catalog.knowledge_base_sources:
        lines.append("### Knowledge Base Sources")
        for kb_source in source_catalog.knowledge_base_sources:
            lines.append(
                f"[{kb_source.identifier}] Collection: {kb_source.collection.strip()} | Document: {kb_source.document.strip()}"
            )
    return "\n".join(lines)


def _build_structured_sources(source_catalog: SourceCatalog) -> list[dict[str, Any]]:
    """Return structured source entries for UI consumption."""

    entries: list[dict[str, Any]] = []

    for idx, source in enumerate(source_catalog.web_sources, start=1):
        title = (source.title or "").strip() or source.url
        snippet = (source.snippet or "").strip()
        if not snippet:
            snippet = source.url
        entries.append(
            {
                "id": idx,
                "type": "web",
                "title": title,
                "text": snippet,
                "link": source.url or "",
                "citation": f"[{idx}]",
            }
        )

    for kb_source in source_catalog.knowledge_base_sources:
        collection = (kb_source.collection or "").strip()
        document = (kb_source.document or "").strip()
        description_parts: list[str] = []
        if collection:
            description_parts.append(f"集合: {collection}")
        if document:
            description_parts.append(f"文档: {document}")
        description = " | ".join(description_parts)
        if not description:
            description = f"集合: {collection or 'N/A'}"
        entries.append(
            {
                "id": kb_source.identifier,
                "type": "knowledge_base",
                "title": document or kb_source.identifier,
                "text": description,
                "link": "local",
                "citation": f"[{kb_source.identifier}]",
            }
        )

    return entries


def _remove_duplicate_source_sections(report_text: str) -> str:
    pattern = re.compile(
        r"\n\*\*List of All Relevant Sources.*?(?=\n#{1,6}\s|\Z)",
        flags=re.IGNORECASE | re.DOTALL,
    )
    cleaned = pattern.sub("\n", report_text)
    return cleaned


def _sanitize_findings(findings: str, source_catalog: SourceCatalog) -> str:
    normalized = _normalize_inline_citations(findings, source_catalog)
    lines = normalized.splitlines()
    sanitized_lines: list[str] = []
    for line in lines:
        updated = FINDINGS_BACKTICK_PATTERN.sub(r"\1", line)
        updated = SOURCE_NOTE_PATTERN.sub("", updated)
        updated = re.sub(r"[ \t]{2,}", " ", updated)
        sanitized_lines.append(updated)
    sanitized = "\n".join(sanitized_lines)
    sanitized = re.sub(r"\n{3,}", "\n\n", sanitized)
    return sanitized


_SOURCE_HEADER_PATTERN = re.compile(
    r"---\s*SOURCE\s+(?P<num>\d+):\s*(?P<title>.+?)\s*---",
    flags=re.IGNORECASE,
)
_SOURCE_BLOCK_PATTERN = re.compile(
    r"(---\s*SOURCE\s+\d+:.+?)(?=(?:\n---\s*SOURCE\s+\d+:)|\Z)",
    flags=re.IGNORECASE | re.DOTALL,
)
_SOURCE_METADATA_PREFIXES = (
    "URL:",
    "DOI:",
    "SOURCE_ORIGIN:",
    "VENUE:",
    "AUTHORS:",
    "CITATIONS:",
    "DATE:",
    "TYPE:",
    "SOURCE_ID:",
)


def _render_findings_for_prompt(findings: str, source_catalog: SourceCatalog) -> str:
    """Convert sanitized findings into a compact format for prompt injection."""

    trimmed = (findings or "").strip()
    if not trimmed:
        return "(无可用调研结果)"

    segments: list[tuple[int, str]] = []
    consumed_ranges: list[tuple[int, int]] = []

    for match in _SOURCE_BLOCK_PATTERN.finditer(trimmed):
        block = match.group(1)
        header = _SOURCE_HEADER_PATTERN.search(block)
        if not header:
            continue
        source_num = header.group("num").strip()
        title = header.group("title").strip()
        body_lines: list[str] = []
        for line in block.splitlines()[1:]:
            stripped = line.strip()
            if not stripped:
                body_lines.append("")
                continue
            if stripped.startswith("---"):
                # divider lines made of hyphens
                continue
            if any(stripped.upper().startswith(prefix) for prefix in _SOURCE_METADATA_PREFIXES):
                continue
            body_lines.append(stripped)
        body = "\n".join(body_lines).strip()
        entry_lines = [f"[{source_num}] {title}"]
        if body:
            entry_lines.append(body)
        segments.append((match.start(1), "\n".join(entry_lines)))
        consumed_ranges.append((match.start(1), match.end(1)))

    paragraph_pattern = re.compile(r"(?:^|\n\n)(.*?)(?=\n\n|\Z)", re.DOTALL)
    kb_pattern = re.compile(r"\[KB\s*\d+\]", re.IGNORECASE)
    for match in paragraph_pattern.finditer(trimmed):
        start, end = match.start(1), match.end(1)
        segment = match.group(1).strip()
        if not segment:
            continue
        if any(start >= rng_start and end <= rng_end for rng_start, rng_end in consumed_ranges):
            continue
        if kb_pattern.search(segment):
            segments.append((start, segment))

    if source_catalog and source_catalog.knowledge_base_sources:
        existing_kb_tags: set[str] = set()
        for _, text in segments:
            existing_kb_tags.update(tag.upper() for tag in kb_pattern.findall(text))
        sentinel_offset = len(trimmed) + 1
        for idx, kb_source in enumerate(source_catalog.knowledge_base_sources, start=1):
            tag = f"[{kb_source.identifier}]"
            if tag.upper() in existing_kb_tags:
                continue
            descriptor = (
                f"{tag} Collection: {kb_source.collection.strip()} | "
                f"Document: {kb_source.document.strip()}"
            )
            segments.append((sentinel_offset + idx, descriptor))

    if not segments:
        return trimmed

    segments.sort(key=lambda item: item[0])
    rendered = "\n\n".join(text for _, text in segments).strip()
    return rendered or trimmed


def _filter_findings_by_required_sources(findings: str, required_ids: list[str]) -> str:
    """Return only the portions of findings that match the required source identifiers."""

    if not findings or not required_ids:
        return findings

    normalized_ids: set[str] = set()
    for identifier in required_ids:
        token = (identifier or "").strip()
        if not token or token.lower() == "none":
            continue
        token = token.strip("[]")
        token = re.sub(r"[^0-9a-zA-Z]", "", token).upper()
        if not token:
            continue
        if token.startswith("KB"):
            normalized_ids.add(token)
        elif token.isdigit():
            normalized_ids.add(token)
        else:
            # Allow identifiers like "KB01" or "SOURCE1"
            digits = re.findall(r"\d+", token)
            if token.startswith("KB") and digits:
                normalized_ids.add(f"KB{int(digits[0])}")
            elif digits and token.lower().startswith("SOURCE"):
                normalized_ids.add(str(int(digits[0])))

    if not normalized_ids:
        return findings

    numeric_ids = {item for item in normalized_ids if item.isdigit()}
    kb_ids = {item for item in normalized_ids if item.startswith("KB")}

    selected_segments: list[tuple[int, str]] = []
    seen_offsets: set[int] = set()

    if numeric_ids:
        source_block_pattern = re.compile(
            r"(--- SOURCE (?P<num>\d+):.*?)(?=(?:\n--- SOURCE \d+:)|\Z)",
            re.DOTALL,
        )
        for match in source_block_pattern.finditer(findings):
            source_num = match.group("num")
            if source_num in numeric_ids:
                segment = match.group(1).strip()
                if segment and match.start(1) not in seen_offsets:
                    selected_segments.append((match.start(1), segment))
                    seen_offsets.add(match.start(1))

    if kb_ids:
        paragraph_pattern = re.compile(r"(?:^|\n\n)(.*?)(?=\n\n|\Z)", re.DOTALL)
        for match in paragraph_pattern.finditer(findings):
            segment = match.group(1).strip()
            if not segment:
                continue
            detected = {
                f"KB{int(num)}"
                for num in re.findall(r"KB\s*(\d+)", segment, flags=re.IGNORECASE)
            }
            if detected.intersection(kb_ids):
                offset = match.start(1)
                if offset not in seen_offsets:
                    selected_segments.append((offset, segment))
                    seen_offsets.add(offset)

    if not selected_segments:
        return findings

    selected_segments.sort(key=lambda item: item[0])
    return "\n\n".join(segment for _, segment in selected_segments)


def _build_section_source_text(
    required_ids: list[str],
    source_catalog: SourceCatalog,
    default_text: str,
) -> str:
    """Return a condensed source catalog containing only the requested identifiers."""

    if not required_ids:
        return default_text

    normalized_ids: list[str] = []
    for raw in required_ids:
        token = str(raw or "").strip()
        if not token:
            continue
        token = token.strip("[]").strip()
        if not token:
            continue
        normalized_ids.append(token.upper())

    if not normalized_ids:
        return default_text

    web_lookup = {
        str(index): source
        for index, source in enumerate(source_catalog.web_sources, start=1)
    }
    kb_lookup = {
        kb.identifier.upper(): kb
        for kb in source_catalog.knowledge_base_sources
    }

    lines: list[str] = []
    for identifier in normalized_ids:
        if identifier.startswith("KB"):
            kb_entry = kb_lookup.get(identifier)
            if not kb_entry:
                continue
            lines.append(
                f"[{kb_entry.identifier}] Collection: {kb_entry.collection.strip()} | Document: {kb_entry.document.strip()}"
            )
        else:
            digits = re.findall(r"\d+", identifier)
            picked = None
            index_value = None
            for item in digits:
                if item in web_lookup:
                    picked = web_lookup[item]
                    index_value = item
                    break
            if not picked or not index_value:
                continue
            title = picked.title.strip() or picked.url
            lines.append(f"[{index_value}] {title}: {picked.url}")

    if not lines:
        return default_text

    header = "### Section Sources"
    return "\n".join([header] + lines)


def _summarize_written_sections(contents: list[str]) -> str:
    """Produce a compact overview of already written sections."""

    if not contents:
        return "(尚未写入章节)"

    results: list[str] = []
    for index, section_text in enumerate(contents, start=1):
        lines = section_text.splitlines()
        title = f"章节 {index}"
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("##"):
                candidate = stripped.lstrip("# ").strip()
                if candidate:
                    title = candidate
                break
        body_lines = [
            line.strip()
            for line in lines
            if line.strip() and not line.strip().startswith("#")
        ]
        snippet = " ".join(body_lines)
        snippet = re.sub(r"\s+", " ", snippet)
        if not snippet:
            snippet = "(内容待补充)"
        max_len = 160
        if len(snippet) > max_len:
            snippet = snippet[: max_len - 1].rstrip() + "…"
        results.append(f"- {title}: {snippet}")
    return "\n".join(results)


def _post_process_final_report(content: str, source_catalog: SourceCatalog) -> str:
    normalized = _normalize_inline_citations(content, source_catalog)
    normalized = _normalize_kb_citations(normalized, source_catalog)
    normalized = _strip_unused_kb_citations(normalized, source_catalog)
    normalized = _format_markdown_report(normalized)
    normalized = _remove_duplicate_source_sections(normalized)
    appendix = _build_sources_appendix(source_catalog)
    if appendix and "### Sources" not in normalized:
        normalized = normalized.rstrip() + "\n\n" + appendix + "\n"
    elif appendix:
        normalized = normalized.rstrip() + "\n"
    elif not normalized.endswith("\n"):
        normalized += "\n"
    return normalized


async def _generate_report_outline(
    configurable: Configuration,
    runnable_config: RunnableConfig,
    research_brief: str,
    messages_blob: str,
    findings: str,
    source_catalog_text: str,
    model_name: str,
    model_max_tokens: int,
    max_attempts: int = MAX_OUTLINE_ATTEMPTS,
) -> ReportOutline:
    last_error: Exception | None = None
    for attempt in range(max_attempts):
        try:
            prompt_template = get_prompt("final_report_outline_prompt", configurable)
            prompt = prompt_template.format(
                research_brief=research_brief,
                messages=messages_blob,
                findings=findings,
                source_catalog=source_catalog_text,
            )
            model_config = get_model_config_for_init_chat_model(
                model_name,
                model_max_tokens,
                runnable_config,
                ["langsmith:nostream"],
            )
            response = await (
                configurable_model
                .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
                .with_config(model_config)
                .ainvoke([HumanMessage(content=prompt)])
            )
            content = getattr(response, "content", response)
            if isinstance(content, list):
                content = "".join(str(part) for part in content)
            cleaned = str(content).strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.strip("`")
                if cleaned.lower().startswith("json"):
                    cleaned = cleaned[4:]
                cleaned = cleaned.strip()
            outline_payload = json.loads(cleaned)
            sections_data = outline_payload.get("sections")
            if not isinstance(sections_data, list) or not sections_data:
                raise ValueError("outline payload missing sections")
            sections: list[ReportOutlineSection] = []
            for raw_section in sections_data:
                if not isinstance(raw_section, dict):
                    raise ValueError("invalid section entry")
                required_source_ids = raw_section.get("required_source_ids", []) or []
                if isinstance(required_source_ids, list):
                    required_source_ids = [str(item) for item in required_source_ids]
                else:
                    required_source_ids = [str(required_source_ids)]
                sections.append(
                    ReportOutlineSection(
                        key=str(raw_section.get("key", "")),
                        title=str(raw_section.get("title", "")),
                        objectives=str(raw_section.get("objectives", "")),
                        required_source_ids=required_source_ids,
                    )
                )
            outline = ReportOutline(sections=sections)
            if not outline.sections:
                raise ValueError("outline returned 0 sections")
            return outline
        except Exception as exc:  # noqa: PERF203
            last_error = exc
            log_event(configurable, f"Outline generation attempt {attempt + 1} failed: {exc}", logging.WARNING)
    raise OutlineGenerationError(str(last_error) if last_error else "unknown error")


async def _write_report_section(
    configurable: Configuration,
    runnable_config: RunnableConfig,
    section: ReportOutlineSection,
    source_catalog_text: str,
    source_catalog: SourceCatalog,
    research_brief: str,
    messages_blob: str,
    findings: str,
    written_sections: list[str],
    model_name: str,
    model_max_tokens: int,
    max_attempts: int = MAX_SECTION_ATTEMPTS,
) -> str:
    written_sections_summary = _summarize_written_sections(written_sections)
    required_source_ids = ", ".join(section.required_source_ids) if section.required_source_ids else "None"
    effective_findings = findings
    if section.required_source_ids:
        effective_findings = _filter_findings_by_required_sources(findings, section.required_source_ids)

    section_source_text = _build_section_source_text(section.required_source_ids, source_catalog, source_catalog_text)

    base_template = section.prompt_template or get_prompt("final_report_section_prompt", configurable)
    context = {
        "research_brief": research_brief,
        "messages": messages_blob,
        "section_title": section.title,
        "section_objectives": section.objectives,
        "required_source_ids": required_source_ids,
        "source_catalog": section_source_text,
        "written_sections": written_sections_summary,
        "findings": _render_findings_for_prompt(effective_findings, source_catalog),
        "min_characters": section.min_characters if section.min_characters is not None else "未指定",
        "existing_content": "",
    }

    last_error: Exception | None = None
    for attempt in range(max_attempts):
        try:
            prompt = _format_prompt_template(base_template, context)
            model_config = get_model_config_for_init_chat_model(
                model_name,
                model_max_tokens,
                runnable_config,
                ["langsmith:nostream"],
            )
            async def _invoke(prompt_text: str) -> str:
                response = await (
                    configurable_model
                    .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
                    .with_config(model_config)
                    .ainvoke([HumanMessage(content=prompt_text)])
                )
                section_text_inner = getattr(response, "content", response)
                if isinstance(section_text_inner, list):
                    section_text_inner = "".join(str(part) for part in section_text_inner)
                section_text_inner = str(section_text_inner).strip()
                if not section_text_inner:
                    raise ValueError("empty section returned")
                if is_html_error_page(section_text_inner):
                    raise ValueError("model returned HTML error page")
                return section_text_inner

            section_text = await _invoke(prompt)
            current_text = section_text

            for continuation in section.continuations:
                if continuation.min_characters is not None and _character_count(current_text) >= continuation.min_characters:
                    continue
                if not continuation.prompt_template:
                    continue
                continuation_context = dict(context)
                continuation_context["existing_content"] = current_text
                continuation_prompt = _format_prompt_template(continuation.prompt_template, continuation_context)
                continuation_text = await _invoke(continuation_prompt)
                if continuation_text:
                    current_text = (current_text + "\n\n" + continuation_text).strip()

            if section.min_characters is not None and _character_count(current_text) < section.min_characters:
                log_event(
                    configurable,
                    f"⚠️ Section '{section.title}' length {len(current_text)} chars below configured minimum {section.min_characters}",
                    logging.INFO,
                )
            return current_text
        except Exception as exc:  # noqa: PERF203
            last_error = exc
            log_event(configurable, f"Section '{section.title}' attempt {attempt + 1} failed: {exc}", logging.WARNING)
    raise SectionGenerationError(str(last_error) if last_error else "unknown error")


def _build_strict_outline(configurable: Configuration) -> ReportOutline | None:
    """Construct a deterministic outline from YAML when strict mode is enabled."""

    if configurable.final_report_mode != "strict":
        return None
    if not configurable.final_report_sections:
        return None

    sections: list[ReportOutlineSection] = []
    for section_cfg in configurable.final_report_sections:
        continuations = [
            ReportSectionContinuation(
                prompt_template=cont.prompt,
                min_characters=cont.min_characters,
            )
            for cont in section_cfg.continuations
            if cont.prompt
        ]
        sections.append(
            ReportOutlineSection(
                key=section_cfg.key,
                title=section_cfg.title,
                objectives=section_cfg.objectives,
                required_source_ids=section_cfg.required_source_ids,
                prompt_template=section_cfg.prompt,
                min_characters=section_cfg.min_characters,
                continuations=continuations,
            )
        )

    return ReportOutline(sections=sections)


async def _allocate_strict_section_sources(
    configurable: Configuration,
    runnable_config: RunnableConfig,
    outline: ReportOutline,
    findings: str,
    source_catalog_text: str,
    research_brief: str,
    messages_blob: str,
) -> ReportOutline:
    """Use an LLM to assign required_source_ids to strict sections lacking them."""

    if configurable.final_report_mode != "strict":
        return outline

    missing = [section for section in outline.sections if not (section.required_source_ids or [])]
    if not missing:
        return outline

    def _format_section_entry(index: int, section: ReportOutlineSection) -> str:
        lines = [f"{index}. Title: {section.title}"]
        if section.key:
            lines.append(f"   Key: {section.key}")
        if section.objectives:
            lines.append(f"   Objectives: {section.objectives}")
        return "\n".join(lines)

    sections_blob = "\n\n".join(
        _format_section_entry(idx, section)
        for idx, section in enumerate(outline.sections, start=1)
    )

    prompt_template = get_prompt("strict_section_source_allocation_prompt", configurable)
    allocation_prompt = prompt_template.format(
        findings=findings,
        source_catalog=source_catalog_text,
        sections=sections_blob,
        research_brief=research_brief,
        messages=messages_blob,
    )

    model_config = get_model_config_for_init_chat_model(
        configurable.research_model,
        configurable.research_model_max_tokens,
        runnable_config,
        ["langsmith:nostream"],
    )

    model = (
        configurable_model
        .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
        .with_config(model_config)
    )

    try:
        response = await model.ainvoke([HumanMessage(content=allocation_prompt)])
        content = getattr(response, "content", response)
        if isinstance(content, list):
            content = "".join(str(part) for part in content)
        cleaned = str(content).strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:]
            cleaned = cleaned.strip()
        payload = json.loads(cleaned)
    except Exception as exc:
        log_event(
            configurable,
            f"Strict source allocation failed: {exc}",
            logging.WARNING,
        )
        return outline

    assignments = payload.get("sections")
    if not isinstance(assignments, list):
        log_event(
            configurable,
            "Strict source allocation returned invalid payload; leaving outline unchanged.",
            logging.WARNING,
        )
        return outline

    key_map: dict[str, int] = {}
    title_map: dict[str, int] = {}
    for idx, section in enumerate(outline.sections):
        if section.key:
            key_map[section.key.strip().lower()] = idx
        normalized_title = re.sub(r"\s+", "", (section.title or "")).lower()
        if normalized_title:
            title_map[normalized_title] = idx

    updated_sections = 0
    for entry in assignments:
        if not isinstance(entry, dict):
            continue
        raw_ids = entry.get("required_source_ids") or []
        if not isinstance(raw_ids, list):
            continue
        normalized_ids = []
        for item in raw_ids:
            text = str(item or "").strip()
            if not text:
                continue
            normalized_ids.append(text.strip("[]"))
        if not normalized_ids:
            continue
        idx: Optional[int] = None
        key_value = entry.get("key")
        if isinstance(key_value, str):
            idx = key_map.get(key_value.strip().lower())
        if idx is None:
            title_value = entry.get("title")
            if isinstance(title_value, str):
                normalized = re.sub(r"\s+", "", title_value).lower()
                idx = title_map.get(normalized)
        if idx is None:
            continue
        target_section = outline.sections[idx]
        if target_section.required_source_ids:
            continue
        target_section.required_source_ids = normalized_ids
        updated_sections += 1

    if updated_sections:
        log_event(
            configurable,
            f"📌 Assigned sources to {updated_sections} strict sections",
        )
    return outline


async def _attempt_sectioned_report(
    configurable: Configuration,
    runnable_config: RunnableConfig,
    research_brief: str,
    messages_blob: str,
    findings: str,
    source_catalog: SourceCatalog,
    model_name: str,
    state: AgentState,
) -> str:
    model_max_tokens = get_model_token_limit(model_name) or configurable.final_report_model_max_tokens
    source_catalog_text = source_catalog.to_prompt_block()
    strict_mode = configurable.final_report_mode == "strict"
    outline = _build_user_outline(state, configurable)
    if outline is None:
        outline = _build_strict_outline(configurable)
    if outline is None:
        outline = await _generate_report_outline(
            configurable,
            runnable_config,
            research_brief,
            messages_blob,
            findings,
            source_catalog_text,
            model_name,
            model_max_tokens,
        )
    if strict_mode and outline is not None:
        outline = await _allocate_strict_section_sources(
            configurable,
            runnable_config,
            outline,
            findings,
            source_catalog_text,
            research_brief,
            messages_blob,
        )

    written_sections: list[str] = []
    section_bodies: list[str] = []
    for section in outline.sections:
        section_text = await _write_report_section(
            configurable,
            runnable_config,
            section,
            source_catalog_text,
            source_catalog,
            research_brief,
            messages_blob,
            findings,
            written_sections,
            model_name,
            model_max_tokens,
        )
        written_sections.append(section_text)
        section_bodies.append(section_text)
        log_event(
            configurable,
            f"📝 Section '{section.title}' generated with {len(section_text)} characters using {model_name}",
        )

    combined_body = "\n\n".join(section_bodies)
    normalized = _post_process_final_report(combined_body, source_catalog)
    log_event(configurable, f"📄 Sectioned report total length: {len(normalized)} characters")
    return normalized


async def _single_pass_final_report(
    configurable: Configuration,
    runnable_config: RunnableConfig,
    research_brief: str,
    messages_blob: str,
    findings: str,
    source_catalog: SourceCatalog,
    fallback_plan: list[tuple[str, str]],
) -> str:
    for model_name, _reason in fallback_plan:
        model_max_tokens = get_model_token_limit(model_name) or configurable.final_report_model_max_tokens
        findings_blob = findings
        findings_token_limit = None
        for attempt in range(1, MAX_MODEL_ATTEMPTS + 1):
            final_report_prompt_template = get_prompt("final_report_generation_prompt", configurable)
            final_report_prompt = final_report_prompt_template.format(
                research_brief=research_brief,
                messages=messages_blob,
                findings=_render_findings_for_prompt(findings_blob, source_catalog),
                date=get_today_str(),
            )
            writer_model_config = get_model_config_for_init_chat_model(
                model_name,
                model_max_tokens,
                runnable_config,
                ["langsmith:nostream"],
            )
            try:
                final_report_message = await (
                    configurable_model
                    .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
                    .with_config(writer_model_config)
                    .ainvoke([HumanMessage(content=final_report_prompt)])
                )
                content = getattr(final_report_message, "content", final_report_message)
                if isinstance(content, list):
                    content = "".join(str(part) for part in content)
                normalized_content = _post_process_final_report(str(content), source_catalog)
                log_event(
                    configurable,
                    f"📝 Single-pass report generated using {model_name} attempt {attempt} length {len(normalized_content)}",
                )
                return normalized_content
            except Exception as exc:  # noqa: PERF203
                if is_token_limit_exceeded(exc, model_name):
                    if findings_token_limit is None:
                        model_token_limit = get_model_token_limit(model_name)
                        if not model_token_limit:
                            raise ReportSynthesisError(
                                "Token limit exceeded and model limit unknown during single-pass fallback"
                            ) from exc
                        findings_token_limit = model_token_limit * 4
                    else:
                        findings_token_limit = int(findings_token_limit * 0.9)
                    log_event(
                        configurable,
                        f"Reducing single-pass findings to {findings_token_limit} characters",
                        logging.WARNING,
                    )
                    findings_blob = findings_blob[:findings_token_limit]
                    continue
                retriable, suggested = should_retry_with_different_model(exc, model_name)
                if retriable and suggested != model_name:
                    break  # move to next model in plan
                if attempt >= MAX_MODEL_ATTEMPTS:
                    raise ReportSynthesisError(str(exc))
        else:
            continue
    raise ReportSynthesisError("Single-pass fallback exhausted all models")
async def clarify_with_user(state: AgentState, config: RunnableConfig) -> Command[Literal["write_research_brief", "collect_user_outline", "confirm_research_brief", "__end__"]]:
    configurable = Configuration.from_runnable_config(config)
    custom_cfg = configurable.custom_outline
    if custom_cfg.enabled:
        outline_requested = bool(state.get("outline_request_pending"))
        outline_confirmed = _coerce_outline_plan(state.get("user_outline"))
        confirmation_pending = bool(state.get("outline_confirmation_pending"))
        research_brief_pending = bool(state.get("research_brief_confirmation_pending"))
        research_brief_ready = state.get("research_brief")

        if outline_requested or confirmation_pending or not outline_confirmed:
            return Command(goto="collect_user_outline")

        if research_brief_pending or not research_brief_ready:
            return Command(goto="confirm_research_brief")

        if not configurable.allow_clarification:
            return Command(goto="write_research_brief")
    if not configurable.allow_clarification:
        next_step = "collect_user_outline" if custom_cfg.enabled else "write_research_brief"
        return Command(goto=next_step)
    messages = state["messages"]
    model_config = get_model_config_for_init_chat_model(
        configurable.research_model,
        configurable.research_model_max_tokens,
        config,
        ["langsmith:nostream"]
    )
    model = configurable_model.with_structured_output(ClarifyWithUser).with_retry(stop_after_attempt=configurable.max_structured_output_retries).with_config(model_config)
    clarify_prompt = get_prompt("clarify_with_user_instructions", configurable)
    response = await model.ainvoke([
        HumanMessage(
            content=clarify_prompt.format(
                messages=get_buffer_string(messages),
                date=get_today_str(),
            )
        )
    ])
    if response.need_clarification:
        return Command(
            goto=END,
            update={"messages": [AIMessage(content=response.question)]},
        )
    else:
        return Command(
            goto="write_research_brief",
            update={"messages": [AIMessage(content=response.verification)]},
        )


async def collect_user_outline(state: AgentState, config: RunnableConfig) -> Command[Literal["confirm_research_brief", "__end__"]]:
    base_config = Configuration.from_runnable_config(config)
    custom_cfg = base_config.custom_outline
    if not custom_cfg.enabled:
        return Command(goto="confirm_research_brief")

    messages = state.get("messages", [])
    messages_blob = get_buffer_string(messages)
    outline_draft = _coerce_outline_plan(state.get("user_outline_draft"))
    outline_confirmed = _coerce_outline_plan(state.get("user_outline"))
    outline_confirmation_pending = bool(state.get("outline_confirmation_pending"))

    research_model_config = get_model_config_for_init_chat_model(
        base_config.research_model,
        base_config.research_model_max_tokens,
        config,
        ["langsmith:nostream"],
    )

    if outline_confirmation_pending and outline_draft:
        user_reply = _latest_human_text(messages)
        if not user_reply:
            reminder = "请回复确认章节大纲或说明需要调整的部分，以便继续进行研究。"
            return Command(
                goto=END,
                update={
                    "messages": [AIMessage(content=reminder)],
                    "outline_confirmation_pending": {"type": "override", "value": True},
                },
            )
        confirmation_prompt_template = (
            custom_cfg.outline_confirmation_check_prompt
            or get_prompt("outline_confirmation_check_prompt", base_config)
        )
        confirmation_prompt = confirmation_prompt_template.format(
            outline_summary=_outline_to_summary(outline_draft),
            user_reply=user_reply,
        )
        confirmation_model = (
            configurable_model
            .with_retry(stop_after_attempt=base_config.max_structured_output_retries)
            .with_config(research_model_config)
        )
        raw_confirmation = await confirmation_model.ainvoke([HumanMessage(content=confirmation_prompt)])
        result_payload = _parse_json_response(getattr(raw_confirmation, "content", raw_confirmation))
        result = OutlineConfirmationResult.model_validate(result_payload)
        if result.approved:
            log_event(base_config, "✅ 用户已确认章节大纲")
            return Command(
                goto="confirm_research_brief",
                update={
                    "user_outline": {"type": "override", "value": outline_draft},
                    "user_outline_draft": {"type": "override", "value": None},
                    "outline_confirmation_pending": {"type": "override", "value": False},
                    "outline_request_pending": {"type": "override", "value": False},
                    "outline_last_user_message": {"type": "override", "value": user_reply},
                },
            )
        if result.request_follow_up:
            follow_up_message = result.follow_up_hint or "请补充或调整章节大纲的细节，以便我更新结构。"
            log_event(base_config, f"ℹ️ 用户请求调整大纲：{follow_up_message}")
            return Command(
                goto=END,
                update={
                    "messages": [AIMessage(content=follow_up_message)],
                    "outline_confirmation_pending": {"type": "override", "value": False},
                    "outline_request_pending": {"type": "override", "value": True},
                    "user_outline_draft": {"type": "override", "value": None},
                    "outline_last_user_message": {"type": "override", "value": user_reply},
                },
            )
        ambiguous_msg = "请明确是否确认上述章节大纲，或指出需要修改的部分。"
        return Command(
            goto=END,
            update={
                "messages": [AIMessage(content=ambiguous_msg)],
                "outline_confirmation_pending": {"type": "override", "value": True},
                "outline_last_user_message": {"type": "override", "value": user_reply},
            },
        )

    if outline_confirmed and not state.get("outline_request_pending"):
        return Command(goto="confirm_research_brief")

    outline_request_pending = bool(state.get("outline_request_pending"))

    if not outline_request_pending:
        base_user_message = custom_cfg.outline_request_user_prompt or (
            "请提供本次报告的章节结构，包括每个章节的标题、写作目标、重点信息和期望字数（如无要求可写自定）。"
        )
        request_message = base_user_message.rstrip("。?!；，；\n ") + "？"
        last_human = _latest_human_text(messages)
        log_event(base_config, "ℹ️ 首次请求用户提供章节结构")
        return Command(
            goto=END,
            update={
                "messages": [AIMessage(content=request_message)],
                "outline_request_pending": {"type": "override", "value": True},
                "outline_confirmation_pending": {"type": "override", "value": False},
                "outline_last_user_message": {"type": "override", "value": last_human},
            },
        )

    user_reply = _latest_human_text(messages)
    last_recorded = state.get("outline_last_user_message")
    if not user_reply or not user_reply.strip() or (last_recorded and user_reply.strip() == str(last_recorded).strip()):
        reminder = "仍未收到章节结构，请列出每章标题、目标和字数要求，以便继续。"
        return Command(
            goto=END,
            update={
                "messages": [AIMessage(content=reminder)],
                "outline_request_pending": {"type": "override", "value": True},
                "outline_last_user_message": {"type": "override", "value": last_recorded},
            },
        )

    outline_prompt_template = (
        custom_cfg.outline_request_prompt
        or get_prompt("collect_user_outline_prompt", base_config)
    )
    outline_prompt = outline_prompt_template.format(
        messages=messages_blob,
        date=get_today_str(),
    )
    outline_model = (
        configurable_model
        .with_retry(stop_after_attempt=base_config.max_structured_output_retries)
        .with_config(research_model_config)
    )
    try:
        raw_outline = await outline_model.ainvoke([HumanMessage(content=outline_prompt)])
        outline_payload = _parse_json_response(getattr(raw_outline, "content", raw_outline))
        outline_payload = _normalize_outline_payload(outline_payload)
        outline_response = OutlineCollectionResult.model_validate(outline_payload)
        if outline_response.outline:
            outline_response.outline = _prepare_outline_for_storage(outline_response.outline)
    except Exception as exc:
        log_event(base_config, f"⚠️ 大纲解析失败：{exc}", logging.WARNING)
        clarification_message = "未能解析章节大纲，请以列表形式重新描述每个章节的要求。"
        return Command(
            goto=END,
            update={
                "messages": [AIMessage(content=clarification_message)],
                "outline_request_pending": {"type": "override", "value": True},
                "outline_confirmation_pending": {"type": "override", "value": False},
                "user_outline_draft": {"type": "override", "value": None},
                "outline_last_user_message": {"type": "override", "value": user_reply},
            },
        )

    if outline_response.needs_clarification or not outline_response.outline:
        clarification_prompt = (outline_response.clarification_prompt or "").strip()
        clarification_message = clarification_prompt or "请提供详细的章节结构（标题、内容要点、字数或格式要求）。"
        log_event(base_config, "ℹ️ 请求用户补充章节结构信息")
        return Command(
            goto=END,
            update={
                "messages": [AIMessage(content=clarification_message)],
                "outline_request_pending": {"type": "override", "value": True},
                "outline_confirmation_pending": {"type": "override", "value": False},
                "user_outline_draft": {"type": "override", "value": None},
                "outline_last_user_message": {"type": "override", "value": user_reply},
            },
        )

    outline = outline_response.outline
    summary = _outline_to_summary(outline)
    confirmation_template = (
        custom_cfg.outline_confirmation_prompt
        or get_prompt("outline_confirmation_prompt", base_config)
    )
    confirmation_message = confirmation_template.format(outline_summary=summary)
    log_event(base_config, f"🧩 收集到用户大纲，共 {len(outline.sections)} 个章节")
    return Command(
        goto=END,
            update={
                "messages": [AIMessage(content=confirmation_message)],
                "user_outline_draft": {"type": "override", "value": outline},
                "outline_confirmation_pending": {"type": "override", "value": True},
                "outline_request_pending": {"type": "override", "value": False},
                "outline_last_user_message": {"type": "override", "value": user_reply},
            },
        )


async def confirm_research_brief(state: AgentState, config: RunnableConfig) -> Command[Literal["write_research_brief", "__end__"]]:
    base_config = Configuration.from_runnable_config(config)
    custom_cfg = base_config.custom_outline
    if not custom_cfg.enabled:
        return Command(goto="write_research_brief")
    require_confirmation = custom_cfg.require_research_brief_confirmation

    research_model_config = get_model_config_for_init_chat_model(
        base_config.research_model,
        base_config.research_model_max_tokens,
        config,
        ["langsmith:nostream"],
    )

    if (
        not require_confirmation
        and state.get("research_brief_confirmation_pending")
    ):
        draft_brief = state.get("research_brief_draft") or ""
        log_event(base_config, "✅ 自动确认研究摘要（无需用户确认）")
        return Command(
            goto="write_research_brief",
            update={
                "research_brief": draft_brief,
                "research_brief_draft": {"type": "override", "value": None},
                "research_brief_confirmation_pending": {"type": "override", "value": False},
            },
        )

    if require_confirmation and state.get("research_brief_confirmation_pending"):
        user_reply = _latest_human_text(state.get("messages", []))
        if not user_reply:
            reminder = "请确认研究摘要，若需调整请说明修改方向。"
            return Command(
                goto=END,
                update={
                    "messages": [AIMessage(content=reminder)],
                    "research_brief_confirmation_pending": {"type": "override", "value": True},
                },
            )
        confirmation_template = (
            custom_cfg.research_brief_confirmation_check_prompt
            or get_prompt("research_brief_confirmation_check_prompt", base_config)
        )
        draft_brief = state.get("research_brief_draft") or ""
        confirmation_prompt = confirmation_template.format(
            research_brief=draft_brief,
            user_reply=user_reply,
        )
        confirmation_model = (
            configurable_model
            .with_retry(stop_after_attempt=base_config.max_structured_output_retries)
            .with_config(research_model_config)
        )
        raw_confirmation = await confirmation_model.ainvoke([HumanMessage(content=confirmation_prompt)])
        confirmation_payload = _parse_json_response(getattr(raw_confirmation, "content", raw_confirmation))
        confirmation = ResearchBriefConfirmationResult.model_validate(confirmation_payload)
        if confirmation.approved:
            final_brief = confirmation.revised_brief or draft_brief
            log_event(base_config, "✅ 用户已确认研究摘要")
            return Command(
                goto="write_research_brief",
                update={
                    "research_brief": final_brief,
                    "research_brief_draft": {"type": "override", "value": None},
                    "research_brief_confirmation_pending": {"type": "override", "value": False},
                },
            )
        if confirmation.needs_follow_up:
            follow_up = confirmation.follow_up_message or "请补充或修订研究摘要，以便继续研究。"
            revised_brief = confirmation.revised_brief or draft_brief
            log_event(base_config, f"ℹ️ 用户希望调整研究摘要：{follow_up}")
            return Command(
                goto=END,
                update={
                    "messages": [AIMessage(content=follow_up)],
                    "research_brief_draft": {"type": "override", "value": revised_brief},
                    "research_brief_confirmation_pending": {"type": "override", "value": True},
                },
            )
        neutral_message = "请明确是否确认上述研究摘要，或指出需要修改的部分。"
        return Command(
            goto=END,
            update={
                "messages": [AIMessage(content=neutral_message)],
                "research_brief_confirmation_pending": {"type": "override", "value": True},
            },
        )

    if state.get("research_brief"):
        return Command(goto="write_research_brief")

    outline = _coerce_outline_plan(state.get("user_outline"))
    outline_json = "[]"
    if outline is not None:
        outline_json = json.dumps(
            outline.model_dump(mode="json"),
            indent=2,
            ensure_ascii=False,
        )
    generation_template = (
        custom_cfg.research_brief_generation_prompt
        or get_prompt("custom_research_brief_prompt", base_config)
    )
    generation_prompt = generation_template.format(
        messages=get_buffer_string(state.get("messages", [])),
        outline=outline_json,
        date=get_today_str(),
    )
    brief_model = (
        configurable_model.with_retry(stop_after_attempt=base_config.max_structured_output_retries)
        .with_config(research_model_config)
    )
    draft_message = await brief_model.ainvoke([HumanMessage(content=generation_prompt)])
    draft_brief = getattr(draft_message, "content", draft_message)
    if isinstance(draft_brief, list):
        draft_brief = "".join(str(part) for part in draft_brief)
    draft_brief = str(draft_brief).strip()
    log_event(base_config, f"📝 生成研究摘要草稿，长度 {len(draft_brief)} 字符")

    if not require_confirmation:
        log_event(base_config, "🔁 跳过研究摘要人工确认，直接进入研究阶段")
        return Command(
            goto="write_research_brief",
            update={
                "research_brief": draft_brief,
                "research_brief_draft": {"type": "override", "value": None},
                "research_brief_confirmation_pending": {"type": "override", "value": False},
            },
        )

    confirmation_template = (
        custom_cfg.research_brief_confirmation_prompt
        or get_prompt("research_brief_confirmation_prompt", base_config)
    )
    confirmation_message = confirmation_template.format(research_brief=draft_brief)
    return Command(
        goto=END,
        update={
            "messages": [AIMessage(content=confirmation_message)],
            "research_brief_draft": {"type": "override", "value": draft_brief},
            "research_brief_confirmation_pending": {"type": "override", "value": True},
        },
    )


async def write_research_brief(state: AgentState, config: RunnableConfig)-> Command[Literal["research_supervisor"]]:
    base_config = Configuration.from_runnable_config(config)
    configurable = base_config.for_node("write_research_brief")
    custom_cfg = base_config.custom_outline
    research_model_config = get_model_config_for_init_chat_model(
        configurable.research_model,
        configurable.research_model_max_tokens,
        config,
        ["langsmith:nostream"]
    )
    research_model = configurable_model.with_structured_output(ResearchQuestion).with_retry(stop_after_attempt=configurable.max_structured_output_retries).with_config(research_model_config)
    transform_prompt = get_prompt("transform_messages_into_research_topic_prompt", configurable)
    formatted_prompt = transform_prompt.format(
        messages=get_buffer_string(state.get("messages", [])),
        date=get_today_str(),
    )

    recent_human = _latest_human_text(state.get("messages", []))
    knowledge_query = recent_human or get_buffer_string(state.get("messages", []))
    knowledge_block = await build_node_knowledge_block(
        base_config,
        "write_research_brief",
        _truncate_text(knowledge_query, 800),
    )
    if knowledge_block:
        formatted_prompt = (
            f"{formatted_prompt}\n\n# 节点知识库参考\n{knowledge_block}"
        )
        log_event(
            configurable,
            f"✅ write_research_brief 注入知识库上下文，长度 {len(knowledge_block)}",
        )

    use_existing_brief = custom_cfg.enabled and state.get("research_brief")
    if not use_existing_brief:
        response = await research_model.ainvoke([
            HumanMessage(
                content=formatted_prompt
            )
        ])
        research_brief_text = response.research_brief
    else:
        research_brief_text = state.get("research_brief") or ""

    supervisor_messages: List = [
        SystemMessage(
            content=get_prompt("lead_researcher_prompt", configurable).format(
                date=get_today_str(),
                max_concurrent_research_units=configurable.max_concurrent_research_units,
            )
        ),
        HumanMessage(content=research_brief_text),
    ]

    supervisor_config = base_config.for_node("supervisor")
    supervisor_kb = await build_node_knowledge_block(
        base_config,
        "supervisor",
        _truncate_text(research_brief_text, 800),
    )
    if supervisor_kb:
        supervisor_messages.append(
            SystemMessage(
                content=f"以下知识库摘录可辅助规划：\n{supervisor_kb}"
            )
        )
        log_event(
            supervisor_config,
            f"✅ supervisor 注入知识库上下文，长度 {len(supervisor_kb)}",
        )
    research_brief_value = research_brief_text
    return Command(
        goto="research_supervisor", 
        update={
            "research_brief": research_brief_value,
            "supervisor_messages": {
                "type": "override",
                "value": supervisor_messages,
            }
        }
    )


async def supervisor(state: SupervisorState, config: RunnableConfig) -> Command[Literal["supervisor_tools"]]:
    configurable = Configuration.from_runnable_config(config).for_node("supervisor")
    research_model_config = get_model_config_for_init_chat_model(
        configurable.research_model,
        configurable.research_model_max_tokens,
        config,
        ["langsmith:nostream"]
    )
    lead_researcher_tools = [ConductResearch, ResearchComplete]
    research_model = configurable_model.bind_tools(lead_researcher_tools).with_retry(stop_after_attempt=configurable.max_structured_output_retries).with_config(research_model_config)
    supervisor_messages = state.get("supervisor_messages", [])

    response = await research_model.ainvoke(supervisor_messages)
    return Command(
        goto="supervisor_tools",
        update={
            "supervisor_messages": [response],
            "research_iterations": state.get("research_iterations", 0) + 1,
        }
    )


async def supervisor_tools(state: SupervisorState, config: RunnableConfig) -> Command[Literal["supervisor", "__end__"]]:
    configurable = Configuration.from_runnable_config(config)
    supervisor_messages = state.get("supervisor_messages", [])
    research_iterations = state.get("research_iterations", 0)
    most_recent_message = supervisor_messages[-1]
    # Exit Criteria
    # 1. We have exceeded our max guardrail research iterations
    # 2. No tool calls were made by the supervisor
    # 3. The most recent message contains a ResearchComplete tool call and there is only one tool call in the message
    exceeded_allowed_iterations = research_iterations > configurable.max_researcher_iterations
    no_tool_calls = not most_recent_message.tool_calls
    research_complete_tool_call = any(tool_call["name"] == "ResearchComplete" for tool_call in most_recent_message.tool_calls)

    if exceeded_allowed_iterations or no_tool_calls or research_complete_tool_call:
        reason_parts: list[str] = []
        if exceeded_allowed_iterations:
            reason_parts.append("max iterations reached")
        if no_tool_calls:
            reason_parts.append("no tool calls issued")
        if research_complete_tool_call:
            reason_parts.append("ResearchComplete received")
        if reason_parts:
            log_event(
                configurable,
                f"🛑 Supervisor exiting early ({'; '.join(reason_parts)})",
            )
        extracted_notes = get_notes_from_tool_calls(supervisor_messages)
        existing_notes = state.get("notes", []) or []
        merged_notes = extracted_notes or existing_notes
        existing_raw = state.get("raw_notes", []) or []
        merged_raw = list(existing_raw)
        return Command(
            goto=END,
            update={
                "notes": merged_notes,
                "raw_notes": merged_raw,
                "research_brief": state.get("research_brief", ""),
            }
        )
    # Otherwise, conduct research and gather results.
    try:
        all_conduct_research_calls = [tool_call for tool_call in most_recent_message.tool_calls if tool_call["name"] == "ConductResearch"]
        conduct_research_calls = all_conduct_research_calls[:configurable.max_concurrent_research_units]
        overflow_conduct_research_calls = all_conduct_research_calls[configurable.max_concurrent_research_units:]
        coros = [
            researcher_subgraph.ainvoke({
                "researcher_messages": [
                    HumanMessage(content=tool_call["args"]["research_topic"])
                ],
                "research_topic": tool_call["args"]["research_topic"]
            }, config) 
            for tool_call in conduct_research_calls
        ]
        tool_results = await asyncio.gather(*coros)
        tool_messages = [ToolMessage(
                            content=observation.get("compressed_research", "Error synthesizing research report: Maximum retries exceeded"),
                            name=tool_call["name"],
                            tool_call_id=tool_call["id"]
                        ) for observation, tool_call in zip(tool_results, conduct_research_calls)]
        # Handle any tool calls made > max_concurrent_research_units
        for overflow_conduct_research_call in overflow_conduct_research_calls:
            tool_messages.append(ToolMessage(
                content=f"Error: Did not run this research as you have already exceeded the maximum number of concurrent research units. Please try again with {configurable.max_concurrent_research_units} or fewer research units.",
                name="ConductResearch",
                tool_call_id=overflow_conduct_research_call["id"]
            ))
        raw_notes_batches = [
            [note for note in observation.get("raw_notes", []) if note]
            for observation in tool_results
        ]
        flattened_raw_notes: list[str] = [note for batch in raw_notes_batches for note in batch]
        raw_notes_concat = "\n".join(flattened_raw_notes)
        note_entries = get_notes_from_tool_calls(tool_messages)
        raw_length = len(raw_notes_concat.strip())
        sparse_retry_count = state.get("sparse_retry_count", 0)
        log_event(
            configurable,
            f"📓 收集到笔记 {len(note_entries)} 条，raw_notes 长度 {raw_length} 字符 (重试计数 {sparse_retry_count})",
        )
        min_research_chars = configurable.min_research_notes_chars
        sparse_retry_limit = configurable.max_sparse_research_retries
        if (
            (raw_length < min_research_chars or len(note_entries) < configurable.min_note_entries)
            and sparse_retry_count < sparse_retry_limit
        ):
            log_event(
                configurable,
                "⚠️ 当前研究信息偏少，触发额外一次 ConductResearch 循环",
                logging.WARNING,
            )
            return Command(
                goto="supervisor",
                update={
                    "supervisor_messages": tool_messages,
                    "raw_notes": flattened_raw_notes,
                    "notes": note_entries,
                    "sparse_retry_count": sparse_retry_count + 1,
                },
            )
        return Command(
            goto="supervisor",
            update={
                "supervisor_messages": tool_messages,
                "raw_notes": flattened_raw_notes,
                "notes": note_entries,
                "sparse_retry_count": sparse_retry_count,
            },
        )
    except Exception as e:
        if is_token_limit_exceeded(e, configurable.research_model):
            log_event(configurable, f"Token limit exceeded while reflecting: {e}", logging.WARNING)
        else:
            log_event(configurable, f"Other error in reflection phase: {e}", logging.ERROR)
        return Command(
            goto=END,
            update={
                "notes": get_notes_from_tool_calls(supervisor_messages),
                "research_brief": state.get("research_brief", "")
            }
        )


supervisor_builder = StateGraph(SupervisorState, config_schema=Configuration)
supervisor_builder.add_node("supervisor", supervisor)
supervisor_builder.add_node("supervisor_tools", supervisor_tools)
supervisor_builder.add_edge(START, "supervisor")
supervisor_subgraph = supervisor_builder.compile()


async def researcher(state: ResearcherState, config: RunnableConfig) -> Command[Literal["researcher_tools"]]:
    configurable = Configuration.from_runnable_config(config).for_node("researcher")
    researcher_messages = state.get("researcher_messages", [])
    tools = await get_all_tools(config, node_name="researcher")
    if len(tools) == 0:
        raise ValueError("No tools found to conduct research: Please configure either your search API or add MCP tools to your configuration.")
    research_model_config = get_model_config_for_init_chat_model(
        configurable.research_model,
        configurable.research_model_max_tokens,
        config,
        ["langsmith:nostream"]
    )
    researcher_system_prompt = get_prompt("research_system_prompt", configurable).format(
        mcp_prompt=configurable.mcp_prompt or "",
        date=get_today_str(),
    )
    research_model = configurable_model.bind_tools(tools).with_retry(stop_after_attempt=configurable.max_structured_output_retries).with_config(research_model_config)
    response = await research_model.ainvoke([SystemMessage(content=researcher_system_prompt)] + researcher_messages)
    return Command(
        goto="researcher_tools",
        update={
            "researcher_messages": [response],
            "tool_call_iterations": state.get("tool_call_iterations", 0) + 1
        }
    )


async def execute_tool_safely(tool, args, config):
    try:
        return await tool.ainvoke(args, config)
    except RAGRetrievalError:
        raise
    except Exception as e:
        return f"Error executing tool: {str(e)}"


async def researcher_tools(state: ResearcherState, config: RunnableConfig) -> Command[Literal["researcher", "compress_research"]]:
    configurable = Configuration.from_runnable_config(config).for_node("researcher")
    researcher_messages = state.get("researcher_messages", [])
    most_recent_message = researcher_messages[-1]
    # Early Exit Criteria: No tool calls (or native web search calls)were made by the researcher
    if not most_recent_message.tool_calls and not (openai_websearch_called(most_recent_message) or anthropic_websearch_called(most_recent_message)):
        return Command(
            goto="compress_research",
        )
    # Otherwise, execute tools and gather results.
    tools = await get_all_tools(config, node_name="researcher")
    tools_by_name = {tool.name if hasattr(tool, "name") else tool.get("name", "web_search"):tool for tool in tools}
    tool_calls = most_recent_message.tool_calls
    log_event(configurable, f"🛠️ Researcher executing {len(tool_calls)} tool call(s)")
    coros = [execute_tool_safely(tools_by_name[tool_call["name"]], tool_call["args"], config) for tool_call in tool_calls]
    observations = await asyncio.gather(*coros)
    for tool_call, observation in zip(tool_calls, observations):
        preview = str(observation)
        log_event(configurable, f"🔧 Tool {tool_call['name']} returned {len(preview)} characters")
    tool_outputs = [ToolMessage(
                        content=observation,
                        name=tool_call["name"],
                        tool_call_id=tool_call["id"]
                    ) for observation, tool_call in zip(observations, tool_calls)]
    
    # Late Exit Criteria: We have exceeded our max guardrail tool call iterations or the most recent message contains a ResearchComplete tool call
    # These are late exit criteria because we need to add ToolMessages
    if state.get("tool_call_iterations", 0) >= configurable.max_react_tool_calls or any(tool_call["name"] == "ResearchComplete" for tool_call in most_recent_message.tool_calls):
        log_event(configurable, "➡️ Researcher moving to compress_research")
        return Command(
            goto="compress_research",
            update={
                "researcher_messages": tool_outputs,
            }
        )
    log_event(configurable, "🔁 Researcher requesting another round of tool planning")
    return Command(
        goto="researcher",
        update={
            "researcher_messages": tool_outputs,
        }
    )


async def compress_research(state: ResearcherState, config: RunnableConfig):
    configurable = Configuration.from_runnable_config(config)
    researcher_messages = state.get("researcher_messages", [])
    researcher_messages.append(
        HumanMessage(content=get_prompt("compress_research_simple_human_message", configurable))
    )
    fallback_plan = _build_model_fallback_plan(configurable.compression_model)
    base_messages = list(researcher_messages)
    filtered_raw_messages = [
        str(m.content)
        for m in filter_messages(base_messages, include_types=["tool", "ai"])
        if "[ERROR:" not in str(m.content)
    ]

    for model_name, reason in fallback_plan:
        model_max_tokens = get_model_token_limit(model_name) or configurable.compression_model_max_tokens
        synthesizer_model_config = get_model_config_for_init_chat_model(
            model_name,
            model_max_tokens,
            config,
            ["langsmith:nostream"],
        )
        synthesizer_model = configurable_model.with_config(synthesizer_model_config)
        attempt_messages = list(base_messages)
        for attempt in range(1, MAX_MODEL_ATTEMPTS + 1):
            try:
                log_event(
                    configurable,
                    f"🧠 压缩阶段使用 {model_name} ({reason}) 第 {attempt}/{MAX_MODEL_ATTEMPTS} 次尝试",
                )
                response = await asyncio.wait_for(
                    synthesizer_model.ainvoke(
                        [
                            SystemMessage(
                                content=get_prompt("compress_research_system_prompt", configurable).format(
                                    date=get_today_str()
                                )
                            )
                        ]
                        + attempt_messages
                    ),
                    timeout=120.0,
                )
                response_content = str(response.content)
                if is_html_error_page(response_content):
                    raise ValueError("compression model returned HTML error page")

                filtered_raw = [note for note in filtered_raw_messages if note.strip()]
                if not filtered_raw:
                    filtered_raw = [response_content]
                log_event(
                    configurable,
                    f"✅ 研究压缩成功，模型={model_name} 尝试={attempt} 字符数={len(response_content)}",
                )
                return {
                    "compressed_research": response_content,
                    "raw_notes": filtered_raw,
                    "notes": filtered_raw,
                }
            except asyncio.TimeoutError:
                log_event(
                    configurable,
                    f"⏰ 研究压缩超时 (模型 {model_name} 尝试 {attempt}/{MAX_MODEL_ATTEMPTS})",
                    logging.WARNING,
                )
                attempt_messages = remove_up_to_last_ai_message(attempt_messages)
                continue
            except Exception as exc:  # noqa: PERF203
                if is_token_limit_exceeded(exc, model_name):
                    attempt_messages = remove_up_to_last_ai_message(attempt_messages)
                    log_event(
                        configurable,
                        f"⚠️ 压缩阶段触发token限制 (模型 {model_name} 尝试 {attempt})，裁剪消息后重试",
                        logging.WARNING,
                    )
                    continue
                err_text = str(exc)
                if is_html_error_page(err_text):
                    log_event(
                        configurable,
                        f"❌ 压缩收到HTML错误 (模型 {model_name} 尝试 {attempt})，继续重试",
                        logging.ERROR,
                    )
                    continue
                log_event(
                    configurable,
                    f"❌ 研究压缩失败 (模型 {model_name} 尝试 {attempt}) -> {err_text}",
                    logging.ERROR,
                )
                break  # 切换下一个模型

    log_event(configurable, "❌ 研究压缩阶段最终失败，返回原始笔记作为 fallback", logging.ERROR)
    fallback_notes = filtered_raw_messages or [
        "研究压缩失败：请参考原始检索笔记。"
    ]
    fallback_text = "\n\n".join(fallback_notes)
    return {
        "compressed_research": fallback_text,
        "raw_notes": fallback_notes,
        "notes": fallback_notes,
    }


researcher_builder = StateGraph(ResearcherState, config_schema=Configuration)
researcher_builder.add_node("researcher", researcher)
researcher_builder.add_node("researcher_tools", researcher_tools)
researcher_builder.add_node("compress_research", compress_research)
researcher_builder.add_edge(START, "researcher")
researcher_builder.add_edge("compress_research", END)
researcher_subgraph = researcher_builder.compile()


def _build_academic_metadata(papers: list[dict]) -> list[str]:
    formatted: list[str] = []
    for idx, paper in enumerate(papers, start=1):
        lines: list[str] = []
        title = paper.get("title") or "Untitled Paper"
        year = paper.get("year", "n.d.")
        lines.append(f"--- SOURCE {idx}: {title} ({year}) ---")
        url = paper.get("url")
        if url:
            lines.append(f"URL: {url}")
        doi = paper.get("doi")
        if doi:
            lines.append(f"DOI: {doi}")
        venue = paper.get("venue")
        if venue:
            lines.append(f"VENUE: {venue}")
        citation_count = paper.get("citation_count")
        if citation_count is not None:
            lines.append(f"CITATIONS: {citation_count}")
        lines.append("SOURCE_ORIGIN: Forward Semantic Scholar")
        authors = paper.get("authors") or []
        if authors:
            lines.append("AUTHORS: " + ", ".join(authors))
        abstract = _truncate_text(paper.get("abstract") or "", 600)
        if abstract:
            lines.append("SUMMARY (Academic):")
            lines.append(abstract)
        lines.append("-" * 80)
        formatted.append("\n".join(lines))
    return formatted


def _dedup_append(existing: list[str], additions: list[str]) -> list[str]:
    result = list(existing)
    for item in additions:
        if item and item not in result:
            result.append(item)
    return result


async def academic_supplement(state: AgentState, config: RunnableConfig) -> Command[Literal["final_report_generation"]]:
    configurable = Configuration.from_runnable_config(config)
    if not configurable.enable_academic_researcher:
        return Command(goto="final_report_generation")

    research_brief = (state.get("research_brief", "") or "").strip()
    try:
        academic_result = await run_academic_pipeline(
            configurable,
            config,
            research_brief,
        )
    except Exception as exc:  # noqa: BLE001
        log_event(configurable, f"⚠️ Academic supplement failed: {exc}", logging.WARNING)
        return Command(goto="final_report_generation")

    existing_notes = [note for note in (state.get("notes", []) or []) if note]
    existing_raw = [note for note in (state.get("raw_notes", []) or []) if note]

    combined_notes = _dedup_append(existing_notes, academic_result.notes)
    academic_metadata = _build_academic_metadata(academic_result.selected_papers)
    combined_raw = _dedup_append(existing_raw, academic_metadata)

    if academic_result.executed_queries:
        query_lines = ["Forward Semantic Scholar queries executed:"]
        for item in academic_result.executed_queries:
            year_filter = item.year or "(none)"
            query_lines.append(f"- {item.query} [year={year_filter}]")
        combined_raw = _dedup_append(combined_raw, ["\n".join(query_lines)])

    return Command(
        goto="final_report_generation",
        update={
            "notes": {"type": "override", "value": combined_notes},
            "raw_notes": {"type": "override", "value": combined_raw},
        },
    )


async def final_report_generation(state: AgentState, config: RunnableConfig):
    notes = state.get("notes", []) or []
    raw_notes = state.get("raw_notes", []) or []
    filtered_notes = [note for note in notes if "[ERROR:" not in note]
    filtered_raw_notes = [note for note in raw_notes if "[ERROR:" not in note]
    combined_notes: list[str] = []
    if filtered_notes:
        combined_notes.extend(filtered_notes)
    if filtered_raw_notes:
        combined_notes.extend(filtered_raw_notes)

    findings = "\n".join(combined_notes)
    source_catalog = extract_source_catalog(findings)
    sanitized_findings = _sanitize_findings(findings, source_catalog)

    configurable = Configuration.from_runnable_config(config)
    cleared_state = {"notes": {"type": "override", "value": []}}
    research_brief = state.get("research_brief", "")
    messages_blob = get_buffer_string(state.get("messages", []))
    structured_sources = _build_structured_sources(source_catalog)

    fallback_plan = _build_model_fallback_plan(configurable.final_report_model)

    log_event(
        configurable,
        f"🧾 Final report generation: notes={len(notes)} raw_notes={len(raw_notes)} filtered_notes={len(filtered_notes)} filtered_raw_notes={len(filtered_raw_notes)} combined={len(combined_notes)}",
    )
    log_event(
        configurable,
        f"📚 Source catalog -> web={len(source_catalog.web_sources)} kb={len(source_catalog.knowledge_base_sources)}",
    )

    for model_name, reason in fallback_plan:
        for attempt in range(1, MAX_MODEL_ATTEMPTS + 1):
            try:
                normalized = await _attempt_sectioned_report(
                    configurable,
                    config,
                    research_brief,
                    messages_blob,
                    sanitized_findings,
                    source_catalog,
                    model_name,
                    state,
                )
                log_event(
                    configurable,
                    f"✅ Sectioned report generated using {model_name} ({reason}) attempt {attempt}",
                )
                update_payload: dict[str, Any] = {
                    "final_report": normalized,
                    "messages": [AIMessage(content=normalized)],
                    **cleared_state,
                }
                if structured_sources:
                    update_payload["sources"] = {
                        "type": "override",
                        "value": structured_sources,
                    }
                return update_payload
            except (OutlineGenerationError, SectionGenerationError, ReportSynthesisError) as exc:
                log_event(
                    configurable,
                    f"⚠️ Sectioned report failed on {model_name} attempt {attempt}: {exc}",
                    logging.WARNING,
                )
                if attempt >= MAX_MODEL_ATTEMPTS:
                    break
                continue

    try:
        normalized = await _single_pass_final_report(
            configurable,
            config,
            research_brief,
            messages_blob,
            sanitized_findings,
            source_catalog,
            fallback_plan,
        )
        log_event(configurable, "✅ Single-pass fallback succeeded")
        update_payload = {
            "final_report": normalized,
            "messages": [AIMessage(content=normalized)],
            **cleared_state,
        }
        if structured_sources:
            update_payload["sources"] = {
                "type": "override",
                "value": structured_sources,
            }
        return update_payload
    except ReportSynthesisError as exc:
        log_event(configurable, f"❌ Single-pass fallback failed: {exc}", logging.ERROR)
        return {
            "final_report": f"Error generating final report: {exc}",
            "messages": [],
            **cleared_state,
        }

deep_researcher_builder = StateGraph(AgentState, config_schema=Configuration)
deep_researcher_builder.add_node("clarify_with_user", clarify_with_user)
deep_researcher_builder.add_node("collect_user_outline", collect_user_outline)
deep_researcher_builder.add_node("confirm_research_brief", confirm_research_brief)
deep_researcher_builder.add_node("write_research_brief", write_research_brief)
deep_researcher_builder.add_node("research_supervisor", supervisor_subgraph)
deep_researcher_builder.add_node("academic_supplement", academic_supplement)
deep_researcher_builder.add_node("final_report_generation", final_report_generation)
deep_researcher_builder.add_edge(START, "clarify_with_user")
# Subsequent transitions are controlled via Command(goto=...) so the graph can pause for user input.
deep_researcher_builder.add_edge("research_supervisor", "academic_supplement")
deep_researcher_builder.add_edge("academic_supplement", "final_report_generation")
deep_researcher_builder.add_edge("final_report_generation", END)

deep_researcher = deep_researcher_builder.compile()
