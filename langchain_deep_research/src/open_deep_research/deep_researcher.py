import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Literal, Sequence, Optional, List, Dict

from langchain.chat_models import init_chat_model
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, ToolMessage, get_buffer_string, filter_messages
from langchain_core.runnables import RunnableConfig
from langgraph.graph import START, END, StateGraph
from langgraph.types import Command
from pydantic import BaseModel, Field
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

    planner_prompt = (
        get_prompt("academic_query_plan_prompt", configurable).format(
            max_queries=configurable.academic_max_queries
        )
        + brief
        + get_prompt("academic_query_plan_suffix", configurable).format(
            max_queries=configurable.academic_max_queries
        )
    )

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
        if sanitized in alias_map:
            return str(alias_map[sanitized])
        if sanitized.isdigit():
            return sanitized
        digit_candidates = re.findall(r"\d+", token)
        for candidate in digit_candidates:
            if candidate in alias_map:
                return str(alias_map[candidate])
        if digit_candidates:
            return digit_candidates[0]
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
        resolved_parts: list[str] = []
        seen_resolved: set[str] = set()
        changed = False
        for part in parts:
            alias_value = _resolve_alias(part)
            if alias_value:
                changed = True
                if alias_value not in seen_resolved:
                    resolved_parts.append(alias_value)
                    seen_resolved.add(alias_value)
                continue
            candidate = part
            if "_" in candidate:
                prefix = candidate.split("_", 1)[0]
                sanitized_prefix = _resolve_alias(prefix)
                if sanitized_prefix:
                    changed = True
                    if sanitized_prefix not in seen_resolved:
                        resolved_parts.append(sanitized_prefix)
                        seen_resolved.add(sanitized_prefix)
                    continue
            if "-" in candidate:
                prefix, _suffix = candidate.split("-", 1)
                prefix_value = _resolve_alias(prefix) or (prefix.strip() if prefix.strip().isdigit() else None)
                if prefix_value:
                    changed = True
                    if prefix_value not in seen_resolved:
                        resolved_parts.append(prefix_value)
                        seen_resolved.add(prefix_value)
                    continue
            resolved_parts.append(candidate)
        if changed:
            return "[" + ", ".join(resolved_parts) + "]"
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
        numeric_only = re.fullmatch(r"\d+", stripped)
        if numeric_only:
            return f"KB{int(stripped)}"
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
    research_brief: str,
    messages_blob: str,
    findings: str,
    written_sections: list[str],
    model_name: str,
    model_max_tokens: int,
    max_attempts: int = MAX_SECTION_ATTEMPTS,
) -> str:
    written_sections_block = "\n\n".join(written_sections) if written_sections else "(No sections written yet)"
    required_source_ids = ", ".join(section.required_source_ids) if section.required_source_ids else "None"

    last_error: Exception | None = None
    for attempt in range(max_attempts):
        try:
            section_prompt_template = get_prompt("final_report_section_prompt", configurable)
            prompt = section_prompt_template.format(
                research_brief=research_brief,
                messages=messages_blob,
                section_title=section.title,
                section_objectives=section.objectives,
                required_source_ids=required_source_ids,
                source_catalog=source_catalog_text,
                written_sections=written_sections_block,
                findings=findings,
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
            section_text = getattr(response, "content", response)
            if isinstance(section_text, list):
                section_text = "".join(str(part) for part in section_text)
            section_text = str(section_text).strip()
            if not section_text:
                raise ValueError("empty section returned")
            if is_html_error_page(section_text):
                raise ValueError("model returned HTML error page")
            return section_text
        except Exception as exc:  # noqa: PERF203
            last_error = exc
            log_event(configurable, f"Section '{section.title}' attempt {attempt + 1} failed: {exc}", logging.WARNING)
    raise SectionGenerationError(str(last_error) if last_error else "unknown error")


async def _attempt_sectioned_report(
    configurable: Configuration,
    runnable_config: RunnableConfig,
    research_brief: str,
    messages_blob: str,
    findings: str,
    source_catalog: SourceCatalog,
    model_name: str,
) -> str:
    model_max_tokens = get_model_token_limit(model_name) or configurable.final_report_model_max_tokens
    source_catalog_text = source_catalog.to_prompt_block()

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

    written_sections: list[str] = []
    section_bodies: list[str] = []
    for section in outline.sections:
        section_text = await _write_report_section(
            configurable,
            runnable_config,
            section,
            source_catalog_text,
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
                findings=findings_blob,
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
async def clarify_with_user(state: AgentState, config: RunnableConfig) -> Command[Literal["write_research_brief", "__end__"]]:
    configurable = Configuration.from_runnable_config(config)
    if not configurable.allow_clarification:
        return Command(goto="write_research_brief")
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
        return Command(goto=END, update={"messages": [AIMessage(content=response.question)]})
    else:
        return Command(goto="write_research_brief", update={"messages": [AIMessage(content=response.verification)]})


async def write_research_brief(state: AgentState, config: RunnableConfig)-> Command[Literal["research_supervisor"]]:
    base_config = Configuration.from_runnable_config(config)
    configurable = base_config.for_node("write_research_brief")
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

    response = await research_model.ainvoke([
        HumanMessage(
            content=formatted_prompt
        )
    ])
    supervisor_messages: List = [
        SystemMessage(
            content=get_prompt("lead_researcher_prompt", configurable).format(
                date=get_today_str(),
                max_concurrent_research_units=configurable.max_concurrent_research_units,
            )
        ),
        HumanMessage(content=response.research_brief),
    ]

    supervisor_config = base_config.for_node("supervisor")
    supervisor_kb = await build_node_knowledge_block(
        base_config,
        "supervisor",
        _truncate_text(response.research_brief, 800),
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
    return Command(
        goto="research_supervisor", 
        update={
            "research_brief": response.research_brief,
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
    exceeded_allowed_iterations = research_iterations >= configurable.max_researcher_iterations
    no_tool_calls = not most_recent_message.tool_calls
    research_complete_tool_call = any(tool_call["name"] == "ResearchComplete" for tool_call in most_recent_message.tool_calls)

    if exceeded_allowed_iterations or no_tool_calls or research_complete_tool_call:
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
                )
                log_event(
                    configurable,
                    f"✅ Sectioned report generated using {model_name} ({reason}) attempt {attempt}",
                )
                return {
                    "final_report": normalized,
                    "messages": [AIMessage(content=normalized)],
                    **cleared_state,
                }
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
        return {
            "final_report": normalized,
            "messages": [AIMessage(content=normalized)],
            **cleared_state,
        }
    except ReportSynthesisError as exc:
        log_event(configurable, f"❌ Single-pass fallback failed: {exc}", logging.ERROR)
        return {
            "final_report": f"Error generating final report: {exc}",
            "messages": [],
            **cleared_state,
        }

deep_researcher_builder = StateGraph(AgentState, config_schema=Configuration)
deep_researcher_builder.add_node("clarify_with_user", clarify_with_user)
deep_researcher_builder.add_node("write_research_brief", write_research_brief)
deep_researcher_builder.add_node("research_supervisor", supervisor_subgraph)
deep_researcher_builder.add_node("academic_supplement", academic_supplement)
deep_researcher_builder.add_node("final_report_generation", final_report_generation)
deep_researcher_builder.add_edge(START, "clarify_with_user")
deep_researcher_builder.add_edge("research_supervisor", "academic_supplement")
deep_researcher_builder.add_edge("academic_supplement", "final_report_generation")
deep_researcher_builder.add_edge("final_report_generation", END)

deep_researcher = deep_researcher_builder.compile()
