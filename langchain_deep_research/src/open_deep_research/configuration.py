from pydantic import BaseModel, Field, ConfigDict
from typing import Any, List, Optional, Dict, Literal
from langchain_core.runnables import RunnableConfig
import os
from enum import Enum

class SearchAPI(Enum):
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    TAVILY = "tavily"
    NONE = "none"

class EmbeddingProvider(Enum):
    OPENAI = "openai"
    SENTENCE_TRANSFORMERS = "sentence_transformers"
    HUGGINGFACE = "huggingface"

class MCPConfig(BaseModel):
    url: Optional[str] = Field(
        default=None,
        optional=True,
    )
    """The URL of the MCP server"""
    tools: Optional[List[str]] = Field(
        default=None,
        optional=True,
    )
    """The tools to make available to the LLM"""
    auth_required: Optional[bool] = Field(
        default=False,
        optional=True,
    )
    """Whether the MCP server requires authentication"""

class RAGCollectionConfig(BaseModel):
    """RAG集合配置"""
    name: str = Field(description="集合名称")
    description: str = Field(description="集合描述")
    embedding_model: str = Field(description="嵌入模型")
    chunk_size: int = Field(default=1000, description="分块大小")
    chunk_overlap: int = Field(default=200, description="分块重叠")
    enabled: bool = Field(default=True, description="是否启用")

class RAGRetrievalConfig(BaseModel):
    """RAG检索配置"""
    default_top_k: int = Field(default=5, description="默认返回文档数量")
    similarity_threshold: float = Field(default=0.7, description="相似度阈值")
    max_content_length: int = Field(default=4000, description="最大内容长度")
    include_metadata: bool = Field(default=True, description="是否包含元数据")
    use_hybrid: bool = Field(default=True, description="启用稠密+稀疏混合检索")
    hybrid_bm25_expansion: int = Field(default=2, description="BM25候选扩展倍数")
    enable_reranker: bool = Field(default=True, description="启用 reranker 阶段")
    reranker_endpoint: Optional[str] = Field(default=None, description="本地BGE reranker服务地址")
    reranker_timeout: float = Field(default=2.0, description="reranker服务超时（秒）")
    reranker_max_candidates: int = Field(default=40, description="参与rerank的候选上限")

class HighRecallRAGConfig(BaseModel):
    """高召回率RAG配置"""
    enable_multi_strategy: bool = Field(default=True, description="启用多策略检索")
    enable_query_expansion: bool = Field(default=True, description="启用查询扩展")
    enable_fuzzy_matching: bool = Field(default=True, description="启用模糊匹配")
    initial_top_k: int = Field(default=20, description="初始检索数量")
    final_top_k: int = Field(default=5, description="最终返回数量")
    min_similarity_threshold: float = Field(default=0.4, description="最低相似度阈值")
    max_similarity_threshold: float = Field(default=0.9, description="最高相似度阈值")
    max_expanded_queries: int = Field(default=3, description="最大扩展查询数量")
    max_keywords: int = Field(default=5, description="最大关键词数量")
    max_synonyms: int = Field(default=3, description="最大同义词数量")
    strategy_weights: Dict[str, float] = Field(
        default={
            'vector_search': 0.4,
            'keyword_search': 0.3,
            'semantic_expansion': 0.2,
            'fuzzy_matching': 0.1
        },
        description="检索策略权重"
    )
    rrf_bonus_factor: float = Field(default=0.1, description="RRF多策略命中加成因子")
    diversity_factor: float = Field(default=0.1, description="结果多样性因子")

class NodeKnowledgeBaseConfig(BaseModel):
    """节点级知识库开关与配置"""

    enabled: bool = Field(default=True, description="是否为该节点启用知识库")
    collections: Optional[List[str]] = Field(
        default=None,
        description="该节点优先使用的集合列表（为空则继承全局设置）",
    )
    data_path: Optional[str] = Field(
        default=None,
        description="该节点使用的知识库数据路径（为空则继承全局设置）",
    )
    top_k: Optional[int] = Field(
        default=None,
        description="覆盖默认检索条目数量",
    )
    similarity_threshold: Optional[float] = Field(
        default=None,
        description="覆盖默认相似度阈值",
    )
    include_metadata: Optional[bool] = Field(
        default=None,
        description="覆盖是否返回元数据的行为",
    )
    description: Optional[str] = Field(
        default=None,
        description="对该节点知识库用途的说明（可选）",
    )

    model_config = ConfigDict(extra="forbid")


class FinalReportContinuationConfig(BaseModel):
    """Controls optional continuation passes for a strict section."""

    prompt: str = Field(description="续写提示词模板")
    min_characters: Optional[int] = Field(
        default=None,
        description="如果已写内容长度不少于该字符数则跳过续写",
    )


class FinalReportSectionConfig(BaseModel):
    """Strict final report section specification."""

    key: str = Field(default="", description="章节唯一标识，可选")
    title: str = Field(description="章节标题")
    prompt: str = Field(description="章节写作提示词模板")
    objectives: str = Field(default="", description="章节写作目标说明")
    required_source_ids: List[str] = Field(default_factory=list, description="强制引用的来源ID")
    min_characters: Optional[int] = Field(
        default=None, description="期望章节最少字符数（用于判定是否触发续写）"
    )
    continuations: List[FinalReportContinuationConfig] = Field(
        default_factory=list,
        description="可选的续写提示词序列",
    )

    model_config = ConfigDict(extra="forbid")


class CustomOutlineConfig(BaseModel):
    """Configuration block enabling user-defined outline workflows."""

    enabled: bool = Field(default=False, description="启用用户自定义章节大纲流程")
    outline_request_user_prompt: Optional[str] = Field(
        default=None,
        description="首次向用户索取章节结构时的提示文案",
    )
    outline_request_prompt: Optional[str] = Field(
        default=None,
        description="向用户收集大纲的提示词，可选覆盖默认值",
    )
    outline_confirmation_prompt: Optional[str] = Field(
        default=None,
        description="总结并向用户确认大纲的提示词",
    )
    outline_confirmation_check_prompt: Optional[str] = Field(
        default=None,
        description="解析用户回复是否确认大纲的提示词",
    )
    outline_validation_prompt: Optional[str] = Field(
        default=None,
        description="当大纲格式不符合要求时的再加工提示词",
    )
    research_brief_generation_prompt: Optional[str] = Field(
        default=None,
        description="基于已确认大纲生成研究摘要的提示词覆盖",
    )
    research_brief_confirmation_prompt: Optional[str] = Field(
        default=None,
        description="向用户确认研究摘要的提示词",
    )
    research_brief_confirmation_check_prompt: Optional[str] = Field(
        default=None,
        description="解析用户对研究摘要反馈的提示词",
    )
    require_research_brief_confirmation: bool = Field(
        default=True,
        description="是否要求用户确认研究摘要后再继续研究流程",
    )
    default_section_prompt: Optional[str] = Field(
        default=None,
        description="用户未提供章节单独提示时使用的默认写作提示词模板",
    )
    max_outline_retries: int = Field(
        default=2,
        description="当大纲解析失败时的最大自动尝试次数",
    )
    model_config = ConfigDict(extra="forbid")


class Configuration(BaseModel):
    # General Configuration
    max_structured_output_retries: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "min": 1,
                "max": 10,
                "description": "Maximum number of retries for structured output calls from models"
            }
        }
    )
    allow_clarification: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to allow the researcher to ask the user clarifying questions before starting research"
            }
        }
    )
    enable_instance_logging: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Enable detailed logging for this research instance"
            }
        }
    )
    max_concurrent_research_units: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 5,
                "min": 1,
                "max": 20,
                "step": 1,
                "description": "Maximum number of research units to run concurrently. This will allow the researcher to use multiple sub-agents to conduct research. Note: with more concurrency, you may run into rate limits."
            }
        }
    )
    # Research Configuration
    search_api: SearchAPI = Field(
        default=SearchAPI.TAVILY,
        metadata={
            "x_oap_ui_config": {
                "type": "select",
                "default": "tavily",
                "description": "Search API to use for research. NOTE: Make sure your Researcher Model supports the selected search API.",
                "options": [
                    {"label": "Tavily", "value": SearchAPI.TAVILY.value},
                    {"label": "OpenAI Native Web Search", "value": SearchAPI.OPENAI.value},
                    {"label": "Anthropic Native Web Search", "value": SearchAPI.ANTHROPIC.value},
                    {"label": "None", "value": SearchAPI.NONE.value}
                ]
            }
        }
    )
    max_researcher_iterations: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 3,
                "min": 1,
                "max": 10,
                "step": 1,
                "description": "Maximum number of research iterations for the Research Supervisor. This is the number of times the Research Supervisor will reflect on the research and ask follow-up questions."
            }
        }
    )
    max_react_tool_calls: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 5,
                "min": 1,
                "max": 30,
                "step": 1,
                "description": "Maximum number of tool calling iterations to make in a single researcher step."
            }
        }
    )
    min_research_notes_chars: int = Field(
        default=2000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2000,
                "min": 0,
                "max": 20000,
                "description": "Minimum total characters of raw notes before the supervisor retries research"
            }
        }
    )
    min_note_entries: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 5,
                "min": 0,
                "max": 50,
                "description": "Minimum number of note entries required before ending research"
            }
        }
    )
    max_sparse_research_retries: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2,
                "min": 0,
                "max": 10,
                "description": "Maximum additional research loops when evidence appears sparse"
            }
        }
    )
    prompt_overrides: Dict[str, str] = Field(default_factory=dict)
    final_report_mode: Literal["auto", "strict"] = Field(default="auto")
    final_report_sections: List[FinalReportSectionConfig] = Field(default_factory=list)
    custom_outline: CustomOutlineConfig = Field(default_factory=CustomOutlineConfig)
    # Model Configuration
    summarization_model: str = Field(
        default="openai:gpt-4.1-nano",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "openai:gpt-4.1-nano",
                "description": "Model for summarizing research results from Tavily search results"
            }
        }
    )
    summarization_model_max_tokens: int = Field(
        default=8192,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 8192,
                "description": "Maximum output tokens for summarization model"
            }
        }
    )
    research_model: str = Field(
        default="openai:gpt-4.1",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "openai:gpt-4.1",
                "description": "Model for conducting research. NOTE: Make sure your Researcher Model supports the selected search API."
            }
        }
    )
    research_model_max_tokens: int = Field(
        default=10000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 10000,
                "description": "Maximum output tokens for research model"
            }
        }
    )
    compression_model: str = Field(
        default="openai:gpt-4.1-mini",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "openai:gpt-4.1-mini",
                "description": "Model for compressing research findings from sub-agents. NOTE: Make sure your Compression Model supports the selected search API."
            }
        }
    )
    compression_model_max_tokens: int = Field(
        default=8192,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 8192,
                "description": "Maximum output tokens for compression model"
            }
        }
    )
    final_report_model: str = Field(
        default="openai:gpt-4.1",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "openai:gpt-4.1",
                "description": "Model for writing the final report from all research findings"
            }
        }
    )
    final_report_model_max_tokens: int = Field(
        default=10000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 10000,
                "description": "Maximum output tokens for final report model"
            }
        }
    )
    enable_semantic_scholar_tool: bool = Field(default=False)
    semantic_scholar_api_key: Optional[str] = Field(default=None, description="Semantic Scholar API key")
    semantic_scholar_contact_email: Optional[str] = Field(default=None, description="Contact email for Semantic Scholar requests")
    semantic_scholar_max_results: int = Field(default=10)
    semantic_scholar_max_results_cap: int = Field(default=30)
    semantic_scholar_rate_limit_seconds: float = Field(default=3.0)
    semantic_scholar_fields: Optional[str] = Field(default=None)

    enable_pubmed_tool: bool = Field(default=False)
    pubmed_api_key: Optional[str] = Field(default=None)
    pubmed_email: Optional[str] = Field(default=None)
    pubmed_max_results: int = Field(default=10)
    pubmed_max_results_cap: int = Field(default=50)
    pubmed_rate_limit_seconds: float = Field(default=0.4)
    enable_arxiv_tool: bool = Field(default=False)
    arxiv_max_results: int = Field(default=10)
    arxiv_max_results_cap: int = Field(default=50)
    arxiv_rate_limit_seconds: float = Field(default=3.0)
    arxiv_category_filter: Optional[str] = Field(default=None)

    enable_forward_semantic_tool: bool = Field(default=False)
    forward_semantic_base_url: str = Field(default="https://lifuai.com/api/v1")
    forward_semantic_api_key: Optional[str] = Field(default=None)
    forward_semantic_rate_limit_seconds: float = Field(default=3.0)
    forward_semantic_max_results: int = Field(default=50)
    forward_semantic_fields: Optional[str] = Field(default="title,authors,year,abstract,citationCount,venue,openAccessPdf")
    forward_semantic_recommendations_enabled: bool = Field(default=False)
    forward_semantic_recommendation_limit: int = Field(default=10)
    forward_semantic_endpoint_path: Optional[str] = Field(default=None)
    forward_semantic_http_method: str = Field(default="POST")

    # Academic researcher pipeline
    enable_academic_researcher: bool = Field(default=False)
    academic_max_queries: int = Field(default=3)
    academic_batch_size: int = Field(default=40)
    academic_pipeline_max_runs: int = Field(default=3)

    # MCP server configuration
    mcp_config: Optional[MCPConfig] = Field(
        default=None,
        optional=True,
        metadata={
            "x_oap_ui_config": {
                "type": "mcp",
                "description": "MCP server configuration"
            }
        }
    )
    mcp_prompt: Optional[str] = Field(
        default=None,
        optional=True,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "description": "Any additional instructions to pass along to the Agent regarding the MCP tools that are available to it."
            }
        }
    )

    # RAG配置
    rag_enabled: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "启用RAG向量检索功能"
            }
        }
    )

    rag_data_path: str = Field(
        default="./data",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "./data",
                "description": "RAG数据根目录路径"
            }
        }
    )

    rag_embedding_provider: EmbeddingProvider = Field(
        default=EmbeddingProvider.OPENAI,
        metadata={
            "x_oap_ui_config": {
                "type": "select",
                "options": ["openai", "sentence_transformers", "huggingface"],
                "default": "openai",
                "description": "嵌入模型提供商"
            }
        }
    )

    rag_embedding_model: str = Field(
        default="text-embedding-3-large",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "text-embedding-3-large",
                "description": "嵌入模型名称"
            }
        }
    )

    rag_embedding_api_base: str = Field(
        default="https://xiaoai.plus/v1",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "https://xiaoai.plus/v1",
                "description": "嵌入API基础URL"
            }
        }
    )

    rag_embedding_dimensions: int = Field(
        default=3072,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3072,
                "description": "嵌入向量维度（text-embedding-3-large默认3072）"
            }
        }
    )

    rag_active_collections: List[str] = Field(
        default=["general"],
        metadata={
            "x_oap_ui_config": {
                "type": "array",
                "default": ["general"],
                "description": "当前激活的RAG集合列表"
            }
        }
    )

    rag_retrieval_config: RAGRetrievalConfig = Field(
        default_factory=RAGRetrievalConfig,
        metadata={
            "x_oap_ui_config": {
                "type": "object",
                "description": "RAG检索配置"
            }
        }
    )

    high_recall_config: HighRecallRAGConfig = Field(
        default_factory=HighRecallRAGConfig,
        metadata={
            "x_oap_ui_config": {
                "type": "object",
                "description": "高召回率检索配置"
            }
        }
    )

    node_knowledge_bases: Dict[str, NodeKnowledgeBaseConfig] = Field(
        default_factory=dict,
        description="节点级知识库配置映射",
    )

    @classmethod
    def from_runnable_config(
        cls, config: Optional[RunnableConfig] = None
    ) -> "Configuration":
        """Create a Configuration instance from a RunnableConfig."""
        configurable = config.get("configurable", {}) if config else {}
        field_names = list(cls.model_fields.keys())
        values: dict[str, Any] = {
            field_name: os.environ.get(field_name.upper(), configurable.get(field_name))
            for field_name in field_names
        }
        return cls(**{k: v for k, v in values.items() if v is not None})

    def get_node_knowledge(self, node_name: Optional[str]) -> Optional[NodeKnowledgeBaseConfig]:
        if not node_name:
            return None
        return self.node_knowledge_bases.get(node_name)

    def node_rag_enabled(self, node_name: Optional[str]) -> bool:
        node_cfg = self.get_node_knowledge(node_name)
        if node_cfg is None:
            return bool(self.rag_enabled)
        if not node_cfg.enabled:
            return False
        return bool(self.rag_enabled)

    def for_node(self, node_name: Optional[str]) -> "Configuration":
        if not node_name:
            return self

        node_cfg = self.get_node_knowledge(node_name)
        if not node_cfg:
            return self

        updates: Dict[str, Any] = {}

        effective_enabled = bool(self.rag_enabled) and node_cfg.enabled
        if effective_enabled != self.rag_enabled:
            updates["rag_enabled"] = effective_enabled
        if node_cfg.collections is not None:
            updates["rag_active_collections"] = list(node_cfg.collections)
        if node_cfg.data_path:
            updates["rag_data_path"] = node_cfg.data_path

        retrieval_overrides = self.rag_retrieval_config.model_copy()
        retrieval_changed = False

        if node_cfg.top_k is not None and node_cfg.top_k > 0:
            retrieval_overrides.default_top_k = node_cfg.top_k
            retrieval_changed = True
        if node_cfg.similarity_threshold is not None:
            retrieval_overrides.similarity_threshold = node_cfg.similarity_threshold
            retrieval_changed = True
        if node_cfg.include_metadata is not None:
            retrieval_overrides.include_metadata = node_cfg.include_metadata
            retrieval_changed = True

        if retrieval_changed:
            updates["rag_retrieval_config"] = retrieval_overrides

        if not updates:
            return self

        return self.model_copy(update=updates)

    class Config:
        arbitrary_types_allowed = True
