import os
import re
import aiohttp
import asyncio
import logging
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Annotated, List, Literal, Dict, Optional, Any
from langchain_core.tools import BaseTool, StructuredTool, tool, ToolException, InjectedToolArg
from langchain_core.messages import HumanMessage, AIMessage, MessageLikeRepresentation, filter_messages
from langchain_core.runnables import RunnableConfig
from langchain_core.language_models import BaseChatModel
from langchain.chat_models import init_chat_model
from tavily import AsyncTavilyClient
from langgraph.config import get_store
try:
    from mcp import McpError
except ModuleNotFoundError:  # pragma: no cover - optional dependency
    class McpError(Exception):
        ...

try:
    from langchain_mcp_adapters.client import MultiServerMCPClient
except ModuleNotFoundError:  # pragma: no cover - optional dependency
    class MultiServerMCPClient:  # type: ignore[override]
        def __init__(self, *_args, **_kwargs):
            raise RuntimeError("langchain_mcp_adapters is required for MCP support")
from open_deep_research.state import Summary, ResearchComplete
from open_deep_research.configuration import SearchAPI, Configuration
from open_deep_research.prompts import get_prompt


_LOGGER_NAME = "open_deep_research.instance"
_LOGGER_INITIALIZED = False


def _ensure_logger() -> logging.Logger:
    global _LOGGER_INITIALIZED
    logger = logging.getLogger(_LOGGER_NAME)
    if not _LOGGER_INITIALIZED:
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
                )
            )
            logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        _LOGGER_INITIALIZED = True
    return logger


def log_event(
    configurable: Configuration | None,
    message: str,
    level: int = logging.INFO,
) -> None:
    logger = _ensure_logger()
    if configurable is None:
        logger.log(level, message)
        return
    if getattr(configurable, "enable_instance_logging", False):
        logger.log(level, message)


@dataclass
class WebSource:
    title: str
    url: str
    snippet: Optional[str] = None


@dataclass
class KnowledgeBaseSource:
    identifier: str
    collection: str
    document: str


_ALIAS_SANITIZE_RE = re.compile(r"[^0-9a-z]+")


def _sanitize_alias(value: str | None) -> str:
    if not value:
        return ""
    cleaned = str(value).strip().lower()
    if cleaned.startswith("source"):
        cleaned = cleaned[6:].strip()
    if cleaned.startswith("uid"):
        cleaned = cleaned[3:].lstrip("=: ")
    cleaned = cleaned.strip("[]{}()")
    cleaned = _ALIAS_SANITIZE_RE.sub("", cleaned)
    return cleaned


def _normalize_title_key(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^0-9a-z]+", "", str(value).strip().lower())


@dataclass
class SourceCatalog:
    web_sources: list[WebSource] = field(default_factory=list)
    knowledge_base_sources: list[KnowledgeBaseSource] = field(default_factory=list)
    alias_map: dict[str, int] = field(default_factory=dict)

    def register_alias(self, alias: str, index: int) -> None:
        sanitized = _sanitize_alias(alias)
        if sanitized:
            self.alias_map[sanitized] = index

    def to_prompt_block(self) -> str:
        lines: list[str] = []
        if self.web_sources:
            lines.append("### External Sources (cite as [n])")
            for idx, source in enumerate(self.web_sources, start=1):
                title = source.title.strip() or source.url
                lines.append(f"[{idx}] {title}: {source.url}")
        if self.knowledge_base_sources:
            lines.append("### Knowledge Base Sources (cite as [KBn])")
            for kb in self.knowledge_base_sources:
                lines.append(
                    f"[{kb.identifier}] Collection: {kb.collection.strip()} | Document: {kb.document.strip()}"
                )
        return "\n".join(lines)


_WEB_SOURCE_HEADER = re.compile(r"---\s*SOURCE\s+\d+:\s*(?P<title>.+?)\s*---", re.IGNORECASE)
_WEB_SOURCE_URL = re.compile(r"URL:\s*(?P<url>\S+)", re.IGNORECASE)
_WEB_SOURCE_DOI = re.compile(r"DOI:\s*(?P<doi>\S+)", re.IGNORECASE)
_KB_SOURCE_PATTERN = re.compile(r"\[RAG-SOURCE:\s*(?P<collection>[^|]+)\|\s*(?P<document>[^\]]+)\]")
_SOURCE_REFERENCE_PATTERN = re.compile(
    r"来源\s*(?:\d+)?\s*[:：]\s*(?:\[[^\]]*\]\s*)?(?P<title>[^,，\n\]]+?)"
    r"(?:\s*[-：:\s]\s*(?P<url>(?:https?://)?[^,，\s\]]+))",
    re.IGNORECASE,
)


def extract_source_catalog(findings: str) -> SourceCatalog:
    """Parse research findings into structured source metadata."""

    lines = [line for line in findings.splitlines() if "[ERROR:" not in line]
    web_sources: list[WebSource] = []
    seen_urls: set[str] = set()
    title_lookup: dict[str, int] = {}
    alias_map: dict[str, int] = {}
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        header_match = _WEB_SOURCE_HEADER.search(line)
        if header_match:
            title = header_match.group("title").strip()
            url = ""
            doi = ""
            block_lines: list[str] = []
            for lookahead in range(idx + 1, len(lines)):
                line_candidate = lines[lookahead]
                if _WEB_SOURCE_HEADER.search(line_candidate):
                    break
                if line_candidate.strip().startswith("--- SOURCE"):
                    break
                block_lines.append(line_candidate)
                if line_candidate.strip().startswith("---") and not line_candidate.strip().startswith("--- SOURCE"):
                    # separator line; stop accumulating but keep for downstream parsing
                    break

            for line_candidate in block_lines[:5]:
                url_match = _WEB_SOURCE_URL.search(line_candidate)
                if url_match:
                    url = url_match.group("url").strip()
                    break
                doi_match = _WEB_SOURCE_DOI.search(line_candidate)
                if doi_match and not doi:
                    doi = doi_match.group("doi").strip()
            if not url and doi:
                normalized_doi = doi
                if normalized_doi.lower().startswith("doi:"):
                    normalized_doi = normalized_doi[4:]
                normalized_doi = normalized_doi.lstrip()
                if normalized_doi.startswith("http"):
                    url = normalized_doi
                else:
                    url = f"https://doi.org/{normalized_doi}"
            summary_lines: list[str] = []
            capturing_summary = False
            for line_candidate in block_lines:
                stripped = line_candidate.strip()
                if stripped.upper().startswith("SUMMARY:"):
                    capturing_summary = True
                    continue
                if capturing_summary:
                    if stripped.startswith("--- SOURCE"):
                        break
                    if stripped.startswith("---"):
                        break
                    summary_lines.append(stripped)
                elif not stripped or stripped.startswith("URL:") or stripped.startswith("DOI:") or stripped.startswith("VENUE:") or stripped.startswith("AUTHORS:") or stripped.startswith("CITATIONS:"):
                    continue
            snippet_text = "\n".join(line for line in summary_lines if line).strip()
            if url and url not in seen_urls:
                web_sources.append(
                    WebSource(
                        title=title or url,
                        url=url,
                        snippet=snippet_text or None,
                    )
                )
                seen_urls.add(url)
                current_index = len(web_sources)
                title_key = _normalize_title_key(title)
                if title_key:
                    title_lookup[title_key] = current_index
                alias_map[str(current_index)] = current_index
                alias_map[_sanitize_alias(f"source {current_index}")] = current_index
            idx += 1
            continue
        idx += 1

    for match in _SOURCE_REFERENCE_PATTERN.finditer(findings):
        url = match.group("url")
        if not url:
            continue
        url = url.strip()
        if not url.startswith("http"):
            url = "https://" + url
        if url in seen_urls:
            continue
        title = match.group("title").strip()
        web_sources.append(WebSource(title=title or url, url=url))
        seen_urls.add(url)
        current_index = len(web_sources)
        title_key = _normalize_title_key(title)
        if title_key:
            title_lookup.setdefault(title_key, current_index)
        alias_map[str(current_index)] = current_index
        alias_map[_sanitize_alias(f"source {current_index}")] = current_index

    kb_sources: list[KnowledgeBaseSource] = []
    seen_pairs: set[tuple[str, str]] = set()
    for match in _KB_SOURCE_PATTERN.finditer(findings):
        collection = match.group("collection").strip()
        document = match.group("document").strip()
        key = (collection, document)
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        identifier = f"KB{len(kb_sources) + 1}"
        kb_sources.append(
            KnowledgeBaseSource(
                identifier=identifier,
                collection=collection,
                document=document,
            )
        )

    uid_pattern = re.compile(r"-\s*(?P<title>.+?)\s*\|\s*uid=(?P<uid>[A-Za-z0-9\-]+)", re.IGNORECASE)
    for match in uid_pattern.finditer(findings):
        title = match.group("title").strip()
        uid = match.group("uid").strip()
        title_key = _normalize_title_key(title)
        idx_for_title = title_lookup.get(title_key)
        if not idx_for_title:
            continue
        sanitized_uid = _sanitize_alias(uid)
        if sanitized_uid:
            alias_map[sanitized_uid] = idx_for_title
            alias_map[_sanitize_alias(f"source {uid}")] = idx_for_title

    catalog = SourceCatalog(
        web_sources=web_sources,
        knowledge_base_sources=kb_sources,
        alias_map=alias_map,
    )
    for alias, index in list(alias_map.items()):
        if alias:
            catalog.alias_map[alias] = index
    return catalog


##########################
# Tavily Search Tool Utils
##########################
TAVILY_SEARCH_DESCRIPTION = (
    "A search engine optimized for comprehensive, accurate, and trusted results. "
    "Useful for when you need to answer questions about current events."
)
@tool(description=TAVILY_SEARCH_DESCRIPTION)
async def tavily_search(
    queries: List[str],
    max_results: Annotated[int, InjectedToolArg] = 5,
    topic: Annotated[Literal["general", "news", "finance"], InjectedToolArg] = "general",
    config: RunnableConfig = None
) -> str:
    """
    Fetches results from Tavily search API.

    Args
        queries (List[str]): List of search queries, you can pass in as many queries as you need.
        max_results (int): Maximum number of results to return
        topic (Literal['general', 'news', 'finance']): Topic to filter results by

    Returns:
        str: A formatted string of search results
    """
    search_results = await tavily_search_async(
        queries,
        max_results=max_results,
        topic=topic,
        include_raw_content=True,
        config=config
    )
    # Format the search results and deduplicate results by URL
    formatted_output = f"Search results: \n\n"
    unique_results = {}
    for response in search_results:
        for result in response['results']:
            url = result['url']
            if url not in unique_results:
                unique_results[url] = {**result, "query": response['query']}
    configurable = Configuration.from_runnable_config(config)
    max_char_to_include = 50_000   # NOTE: This can be tuned by the developer. This character count keeps us safely under input token limits for the latest models.
    # 使用统一的模型配置函数创建摘要模型
    model_kwargs = get_model_config_for_init_chat_model(
        configurable.summarization_model,
        configurable.summarization_model_max_tokens,
        config,
        ["langsmith:nostream"]
    )
    summarization_model = init_chat_model(**model_kwargs).with_structured_output(Summary).with_retry(stop_after_attempt=configurable.max_structured_output_retries)
    async def noop():
        return None
    summarization_tasks = [
        noop() if not result.get("raw_content") else summarize_webpage(
            configurable,
            summarization_model,
            result['raw_content'][:max_char_to_include],
        )
        for result in unique_results.values()
    ]
    summaries = await asyncio.gather(*summarization_tasks)
    summarized_results: Dict[str, Dict[str, str]] = {}
    for url, result, summary in zip(unique_results.keys(), unique_results.values(), summaries):
        content: str | None = None
        if summary is not None:
            summary_text = str(summary)
            if "[ERROR" not in summary_text and not is_html_error_page(summary_text):
                content = summary_text
        if content is None:
            content = _build_summary_fallback_snippet(result)
        summarized_results[url] = {
            "title": result["title"],
            "content": content,
        }
    for i, (url, result) in enumerate(summarized_results.items()):
        formatted_output += f"\n\n--- SOURCE {i+1}: {result['title']} ---\n"
        formatted_output += f"URL: {url}\n\n"
        formatted_output += f"SUMMARY:\n{result['content']}\n\n"
        formatted_output += "\n\n" + "-" * 80 + "\n"
    log_event(configurable, f"🔍 Tavily summarization完成，总共 {len(summarized_results)} 个结果")
    if summarized_results:
        return formatted_output
    else:
        return "No valid search results found. Please try different search queries or use a different search API."


async def tavily_search_async(search_queries, max_results: int = 5, topic: Literal["general", "news", "finance"] = "general", include_raw_content: bool = True, config: RunnableConfig = None):
    tavily_async_client = AsyncTavilyClient(api_key=get_tavily_api_key(config))
    search_tasks = []
    for query in search_queries:
            search_tasks.append(
                tavily_async_client.search(
                    query,
                    max_results=max_results,
                    include_raw_content=include_raw_content,
                    topic=topic
                )
            )
    search_docs = await asyncio.gather(*search_tasks)
    return search_docs

def is_html_error_page(content: str) -> bool:
    """检测是否为HTML错误页面"""
    if not isinstance(content, str):
        return False

    content_lower = content.lower().strip()

    # 检测HTML错误页面的特征
    html_error_indicators = [
        "<!doctype html",
        "<html",
        "error code 524",
        "timeout occurred",
        "cloudflare",
        "server error",
        "internal server error",
        "bad gateway",
        "service unavailable"
    ]

    return any(indicator in content_lower for indicator in html_error_indicators)

async def summarize_webpage(
    configurable: Configuration,
    model: BaseChatModel,
    webpage_content: str,
) -> str | None:
    try:
        # 检查输入内容是否为HTML错误页面
        if is_html_error_page(webpage_content):
            log_event(configurable, "⚠️ 检测到HTML错误页面，跳过网页总结", logging.WARNING)
            return None

        # 适配转发节点：降低超时时间，减少内容长度
        max_content_length = 8000  # 减少内容长度以适配转发节点
        if len(webpage_content) > max_content_length:
            webpage_content = webpage_content[:max_content_length] + "...[内容已截断]"

        summary = await asyncio.wait_for(
            model.ainvoke([
                HumanMessage(
                    content=get_prompt("summarize_webpage_prompt", configurable).format(
                        webpage_content=webpage_content,
                        date=get_today_str(),
                    )
                )
            ]),
            timeout=120.0  # 适配转发节点的超时限制
        )
        payload = f"""<summary>\n{summary.summary}\n</summary>\n\n<key_excerpts>\n{summary.key_excerpts}\n</key_excerpts>"""
        log_event(configurable, f"✅ 网页总结完成，内容长度 {len(payload)} 字符")
        return payload
    except asyncio.TimeoutError:
        log_event(configurable, "⏰ 网页总结超时 - 可能是转发节点限制", logging.WARNING)
        return None
    except Exception as e:
        error_str = str(e)
        log_event(configurable, f"❌ 网页总结失败: {error_str}", logging.ERROR)

        # 检查是否为HTML错误响应
        if is_html_error_page(error_str):
            return None

        # 检查是否为转发节点相关错误
        if any(keyword in error_str.lower() for keyword in ["524", "timeout", "cloudflare", "xiaoai.plus", "sensitive_words_detected"]):
            return None

        return f"[ERROR: summarize_webpage] {error_str}"


def _build_summary_fallback_snippet(result: Dict[str, Any]) -> str:
    title = result.get("title", "未命名文档")
    snippet = result.get("content") or result.get("raw_content", "")
    snippet = str(snippet).strip()
    if snippet:
        trimmed = snippet[:500]
        if len(snippet) > 500:
            trimmed += "..."
    else:
        trimmed = "[内容不可用]"
    return f"<summary>\n{title}\n</summary>\n\n<key_excerpts>\n{trimmed}\n</key_excerpts>"


##########################
# MCP Utils
##########################
async def get_mcp_access_token(
    supabase_token: str,
    base_mcp_url: str,
) -> Optional[Dict[str, Any]]:
    try:
        form_data = {
            "client_id": "mcp_default",
            "subject_token": supabase_token,
            "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
            "resource": base_mcp_url.rstrip("/") + "/mcp",
            "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(
                base_mcp_url.rstrip("/") + "/oauth/token",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data=form_data,
            ) as token_response:
                if token_response.status == 200:
                    token_data = await token_response.json()
                    return token_data
                else:
                    response_text = await token_response.text()
                    logging.error(f"Token exchange failed: {response_text}")
    except Exception as e:
        logging.error(f"Error during token exchange: {e}")
    return None

async def get_tokens(config: RunnableConfig):
    store = get_store()
    thread_id = config.get("configurable", {}).get("thread_id")
    if not thread_id:
        return None
    user_id = config.get("metadata", {}).get("owner")
    if not user_id:
        return None
    tokens = await store.aget((user_id, "tokens"), "data")
    if not tokens:
        return None
    expires_in = tokens.value.get("expires_in")  # seconds until expiration
    created_at = tokens.created_at  # datetime of token creation
    current_time = datetime.now(timezone.utc)
    expiration_time = created_at + timedelta(seconds=expires_in)
    if current_time > expiration_time:
        await store.adelete((user_id, "tokens"), "data")
        return None

    return tokens.value

async def set_tokens(config: RunnableConfig, tokens: dict[str, Any]):
    store = get_store()
    thread_id = config.get("configurable", {}).get("thread_id")
    if not thread_id:
        return
    user_id = config.get("metadata", {}).get("owner")
    if not user_id:
        return
    await store.aput((user_id, "tokens"), "data", tokens)
    return

async def fetch_tokens(config: RunnableConfig) -> dict[str, Any]:
    current_tokens = await get_tokens(config)
    if current_tokens:
        return current_tokens
    supabase_token = config.get("configurable", {}).get("x-supabase-access-token")
    if not supabase_token:
        return None
    mcp_config = config.get("configurable", {}).get("mcp_config")
    if not mcp_config or not mcp_config.get("url"):
        return None
    mcp_tokens = await get_mcp_access_token(supabase_token, mcp_config.get("url"))

    await set_tokens(config, mcp_tokens)
    return mcp_tokens

def wrap_mcp_authenticate_tool(tool: StructuredTool) -> StructuredTool:
    old_coroutine = tool.coroutine
    async def wrapped_mcp_coroutine(**kwargs):
        def _find_first_mcp_error_nested(exc: BaseException) -> McpError | None:
            if isinstance(exc, McpError):
                return exc
            if isinstance(exc, ExceptionGroup):
                for sub_exc in exc.exceptions:
                    if found := _find_first_mcp_error_nested(sub_exc):
                        return found
            return None
        try:
            return await old_coroutine(**kwargs)
        except BaseException as e_orig:
            mcp_error = _find_first_mcp_error_nested(e_orig)
            if not mcp_error:
                raise e_orig
            error_details = mcp_error.error
            is_interaction_required = getattr(error_details, "code", None) == -32003
            error_data = getattr(error_details, "data", None) or {}
            if is_interaction_required:
                message_payload = error_data.get("message", {})
                error_message_text = "Required interaction"
                if isinstance(message_payload, dict):
                    error_message_text = (
                        message_payload.get("text") or error_message_text
                    )
                if url := error_data.get("url"):
                    error_message_text = f"{error_message_text} {url}"
                raise ToolException(error_message_text) from e_orig
            raise e_orig
    tool.coroutine = wrapped_mcp_coroutine
    return tool

async def load_mcp_tools(
    config: RunnableConfig,
    existing_tool_names: set[str],
) -> list[BaseTool]:
    configurable = Configuration.from_runnable_config(config)
    if configurable.mcp_config and configurable.mcp_config.auth_required:
        mcp_tokens = await fetch_tokens(config)
    else:
        mcp_tokens = None
    if not (configurable.mcp_config and configurable.mcp_config.url and configurable.mcp_config.tools and (mcp_tokens or not configurable.mcp_config.auth_required)):
        return []
    tools = []
    # TODO: When the Multi-MCP Server support is merged in OAP, update this code.
    server_url = configurable.mcp_config.url.rstrip("/") + "/mcp"
    mcp_server_config = {
        "server_1":{
            "url": server_url,
            "headers": {"Authorization": f"Bearer {mcp_tokens['access_token']}"} if mcp_tokens else None,
            "transport": "streamable_http"
        }
    }
    try:
        client = MultiServerMCPClient(mcp_server_config)
        mcp_tools = await client.get_tools()
    except Exception as e:
        log_event(None, f"Error loading MCP tools: {e}", logging.ERROR)
        return []
    for tool in mcp_tools:
        if tool.name in existing_tool_names:
            warnings.warn(
                f"Trying to add MCP tool with a name {tool.name} that is already in use - this tool will be ignored."
            )
            continue
        if tool.name not in set(configurable.mcp_config.tools):
            continue
        tools.append(wrap_mcp_authenticate_tool(tool))
    return tools


##########################
# Tool Utils
##########################
async def get_search_tool(search_api: SearchAPI):
    if search_api == SearchAPI.ANTHROPIC:
        return [{"type": "web_search_20250305", "name": "web_search", "max_uses": 5}]
    elif search_api == SearchAPI.OPENAI:
        return [{"type": "web_search_preview"}]
    elif search_api == SearchAPI.TAVILY:
        search_tool = tavily_search
        search_tool.metadata = {**(search_tool.metadata or {}), "type": "search", "name": "web_search"}
        return [search_tool]
    elif search_api == SearchAPI.NONE:
        return []
    
async def get_all_tools(config: RunnableConfig, node_name: Optional[str] = None):
    tools = [tool(ResearchComplete)]
    base_config = Configuration.from_runnable_config(config)
    configurable = base_config.for_node(node_name)

    existing_tool_names: set[str] = set()

    search_api = SearchAPI(get_config_value(configurable.search_api))
    for search_tool in await get_search_tool(search_api):
        name = search_tool.name if hasattr(search_tool, "name") else search_tool.get("name", "web_search")
        if name not in existing_tool_names:
            tools.append(search_tool)
            existing_tool_names.add(name)

    # 添加RAG工具（如果启用）
    if configurable.rag_enabled:
        try:
            from .rag_tool import create_rag_tools
            from .vector_generation_tool import create_vector_generation_tool

            rag_tools = create_rag_tools(configurable)
            vector_gen_tool = create_vector_generation_tool(configurable)

            tools.extend(rag_tools)
            tools.append(vector_gen_tool)

            # 更新工具名称集合
            for t in rag_tools + [vector_gen_tool]:
                existing_tool_names.add(t.name)

        except ImportError as e:
            log_event(None, f"⚠️ RAG工具导入失败: {e}", logging.WARNING)
        except Exception as e:
            log_event(None, f"⚠️ RAG工具初始化失败: {e}", logging.WARNING)

    if configurable.enable_forward_semantic_tool:
        try:
            from tool_extra import create_forward_semantic_tool

            forward_tool = create_forward_semantic_tool(configurable)
            name = getattr(forward_tool, "name", "forward_semantic_search")
            if name not in existing_tool_names:
                tools.append(forward_tool)
                existing_tool_names.add(name)
        except Exception as e:  # pragma: no cover - diagnostic path
            log_event(None, f"⚠️ Forward Semantic 工具初始化失败: {e}", logging.WARNING)

    mcp_tools = await load_mcp_tools(config, existing_tool_names)
    tools.extend(mcp_tools)
    return tools

def get_notes_from_tool_calls(messages: list[MessageLikeRepresentation]):
    return [tool_msg.content for tool_msg in filter_messages(messages, include_types="tool")]


##########################
# Model Provider Native Websearch Utils
##########################
def anthropic_websearch_called(response):
    try:
        usage = response.response_metadata.get("usage")
        if not usage:
            return False
        server_tool_use = usage.get("server_tool_use")
        if not server_tool_use:
            return False
        web_search_requests = server_tool_use.get("web_search_requests")
        if web_search_requests is None:
            return False
        return web_search_requests > 0
    except (AttributeError, TypeError):
        return False

def openai_websearch_called(response):
    tool_outputs = response.additional_kwargs.get("tool_outputs")
    if tool_outputs:
        for tool_output in tool_outputs:
            if tool_output.get("type") == "web_search_call":
                return True
    return False


##########################
# Token Limit Exceeded Utils
##########################
def is_token_limit_exceeded(exception: Exception, model_name: str = None) -> bool:
    error_str = str(exception).lower()
    provider = None
    if model_name:
        model_str = str(model_name).lower()
        if model_str.startswith('openai:'):
            provider = 'openai'
        elif model_str.startswith('anthropic:'):
            provider = 'anthropic'
        elif model_str.startswith('gemini:') or model_str.startswith('google:'):
            provider = 'gemini'
    if provider == 'openai':
        return _check_openai_token_limit(exception, error_str)
    elif provider == 'anthropic':
        return _check_anthropic_token_limit(exception, error_str)
    elif provider == 'gemini':
        return _check_gemini_token_limit(exception, error_str)
    
    return (_check_openai_token_limit(exception, error_str) or
            _check_anthropic_token_limit(exception, error_str) or
            _check_gemini_token_limit(exception, error_str))

def _check_openai_token_limit(exception: Exception, error_str: str) -> bool:
    exception_type = str(type(exception))
    class_name = exception.__class__.__name__
    module_name = getattr(exception.__class__, '__module__', '')
    is_openai_exception = ('openai' in exception_type.lower() or 
                          'openai' in module_name.lower())
    is_bad_request = class_name in ['BadRequestError', 'InvalidRequestError']
    if is_openai_exception and is_bad_request:
        token_keywords = ['token', 'context', 'length', 'maximum context', 'reduce']
        if any(keyword in error_str for keyword in token_keywords):
            return True
    if hasattr(exception, 'code') and hasattr(exception, 'type'):
        if (getattr(exception, 'code', '') == 'context_length_exceeded' or
            getattr(exception, 'type', '') == 'invalid_request_error'):
            return True
    return False

def _check_anthropic_token_limit(exception: Exception, error_str: str) -> bool:
    exception_type = str(type(exception))
    class_name = exception.__class__.__name__
    module_name = getattr(exception.__class__, '__module__', '')
    is_anthropic_exception = ('anthropic' in exception_type.lower() or 
                             'anthropic' in module_name.lower())
    is_bad_request = class_name == 'BadRequestError'
    if is_anthropic_exception and is_bad_request:
        if 'prompt is too long' in error_str:
            return True
    return False

def _check_gemini_token_limit(exception: Exception, error_str: str) -> bool:
    exception_type = str(type(exception))
    class_name = exception.__class__.__name__
    module_name = getattr(exception.__class__, '__module__', '')
    
    is_google_exception = ('google' in exception_type.lower() or 'google' in module_name.lower())
    is_resource_exhausted = class_name in ['ResourceExhausted', 'GoogleGenerativeAIFetchError']
    if is_google_exception and is_resource_exhausted:
        return True
    if 'google.api_core.exceptions.resourceexhausted' in exception_type.lower():
        return True
    
    return False

# NOTE: This may be out of date or not applicable to your models. Please update this as needed.
MODEL_TOKEN_LIMITS = {
    "openai:gpt-4.1-mini": 1047576,
    "openai:gpt-4.1-nano": 1047576,
    "openai:gpt-4.1": 1047576,
    "openai:gemini-2.5-flash": 90000,
    "openai:gemini-2.0-flash": 80000,
    "openai:gemini-2.5-flash-lite": 64000,
    "openai:gpt-4o-mini": 128000,
    "openai:gpt-4o": 128000,
    "openai:o4-mini": 200000,
    "openai:o3-mini": 200000,
    "openai:o3": 200000,
    "openai:o3-pro": 200000,
    "openai:o1": 200000,
    "openai:o1-pro": 200000,
    "anthropic:claude-opus-4": 200000,
    "anthropic:claude-sonnet-4": 200000,
    "anthropic:claude-3-7-sonnet": 200000,
    "anthropic:claude-3-5-sonnet": 200000,
    "anthropic:claude-3-5-haiku": 200000,
    "google:gemini-1.5-pro": 2097152,
    "google:gemini-1.5-flash": 1048576,
    "google:gemini-pro": 32768,
    "cohere:command-r-plus": 128000,
    "cohere:command-r": 128000,
    "cohere:command-light": 4096,
    "cohere:command": 4096,
    "mistral:mistral-large": 32768,
    "mistral:mistral-medium": 32768,
    "mistral:mistral-small": 32768,
    "mistral:mistral-7b-instruct": 32768,
    "ollama:codellama": 16384,
    "ollama:llama2:70b": 4096,
    "ollama:llama2:13b": 4096,
    "ollama:llama2": 4096,
    "ollama:mistral": 32768,
}

def get_model_token_limit(model_string):
    for key, token_limit in MODEL_TOKEN_LIMITS.items():
        if key in model_string:
            return token_limit
    return None

def remove_up_to_last_ai_message(messages: list[MessageLikeRepresentation]) -> list[MessageLikeRepresentation]:
    for i in range(len(messages) - 1, -1, -1):
        if isinstance(messages[i], AIMessage):
            return messages[:i]  # Return everything up to (but not including) the last AI message
    return messages

##########################
# Misc Utils
##########################
def get_today_str() -> str:
    """Get current date in a human-readable format."""
    return datetime.now().strftime("%a %b %-d, %Y")

def get_config_value(value):
    if value is None:
        return None
    if isinstance(value, str):
        return value
    elif isinstance(value, dict):
        return value
    else:
        return value.value

def get_api_key_for_model(model_name: str, config: RunnableConfig):
    """Get API key for a specific model from environment or config."""
    should_get_from_config = os.getenv("GET_API_KEYS_FROM_CONFIG", "false")
    model_name = model_name.lower()
    if should_get_from_config.lower() == "true":
        api_keys = config.get("configurable", {}).get("apiKeys", {})
        if not api_keys:
            return None
        if model_name.startswith("openai:"):
            return api_keys.get("OPENAI_API_KEY")
        elif model_name.startswith("anthropic:"):
            return api_keys.get("ANTHROPIC_API_KEY")
        elif model_name.startswith("google"):
            return api_keys.get("GOOGLE_API_KEY")
        return None
    else:
        if model_name.startswith("openai:"):
            return os.getenv("OPENAI_API_KEY")
        elif model_name.startswith("anthropic:"):
            return os.getenv("ANTHROPIC_API_KEY")
        elif model_name.startswith("google"):
            return os.getenv("GOOGLE_API_KEY")
        return None

def get_tavily_api_key(config: RunnableConfig):
    should_get_from_config = os.getenv("GET_API_KEYS_FROM_CONFIG", "false")
    if should_get_from_config.lower() == "true":
        api_keys = config.get("configurable", {}).get("apiKeys", {})
        if not api_keys:
            return None
        return api_keys.get("TAVILY_API_KEY")
    else:
        return os.getenv("TAVILY_API_KEY")

def get_model_config_for_init_chat_model(model_name: str, max_tokens: int, config: RunnableConfig, tags: list = None):
    """
    获取用于init_chat_model的完整模型配置
    功能：统一处理API密钥和base_url的传递
    创建时间：2025-09-17
    依赖说明：确保所有模型初始化都正确传递API密钥和base_url
    """
    model_config = {
        "model": model_name,
        "max_tokens": max_tokens
    }

    if tags:
        model_config["tags"] = tags

    # 获取API密钥
    api_key = get_api_key_for_model(model_name, config)
    if api_key:
        model_config["api_key"] = api_key
        # 如果是OpenAI模型且有API密钥，也需要传递base_url
        if model_name.lower().startswith("openai:"):
            base_url = os.getenv("OPENAI_API_BASE")
            if base_url:
                model_config["base_url"] = base_url

    return model_config
