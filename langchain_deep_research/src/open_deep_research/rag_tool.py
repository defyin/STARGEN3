"""
RAG工具模块
创建时间: 2025-01-15
依赖: langchain_core, pydantic, rag_service
描述: 提供RAG检索工具，作为AI智能体的工具使用
"""

from typing import List, Optional, Type

from pydantic import BaseModel, Field
from langchain_core.tools import BaseTool

from open_deep_research.rag_service import get_configurable_rag_service
from open_deep_research.configuration import Configuration


class RAGRetrievalError(Exception):
    """Raised when the vector search pipeline encounters an unrecoverable failure."""



class VectorSearchInput(BaseModel):
    """向量检索工具输入参数"""

    query: str = Field(
        description="检索查询，描述需要查找的信息主题或问题"
    )
    collections: Optional[List[str]] = Field(
        default=None,
        description="指定搜索的集合列表，不指定则搜索所有活跃集合"
    )
    top_k: Optional[int] = Field(
        default=None,
        description="返回的相关文档数量，不指定则使用配置默认值"
    )
    similarity_threshold: Optional[float] = Field(
        default=None,
        description="相似度阈值，不指定则使用配置默认值"
    )


class ConfigurableVectorSearchTool(BaseTool):
    """可配置的向量检索工具实现"""
    
    name: str = "vector_search"
    description: str = """从私有知识库中检索相关信息。

这个工具可以帮你：
- 查找已有文档、报告、资料中的相关内容
- 获取特定领域的专业知识
- 检索历史研究成果和数据
- 查找技术文档和最佳实践

参数说明:
- query: 检索查询内容，描述你要查找的信息
- collections: 可选，指定搜索的文档集合
- top_k: 可选，返回结果数量
- similarity_threshold: 可选，相似度阈值

使用示例:
- "人工智能的发展历史"
- "RAG技术的优势和挑战"
- "机器学习算法比较"
"""
    
    args_schema: Type[BaseModel] = VectorSearchInput

    def __init__(self, config: Configuration, **kwargs):
        super().__init__(**kwargs)
        object.__setattr__(self, 'config', config)
    
    def _run(self, **kwargs) -> str:
        """同步执行 - 暂不实现"""
        return "请使用异步版本"

    async def _arun(self, **kwargs) -> str:
        """异步执行向量检索"""
        # 提取参数
        query = kwargs.get('query', '')
        collections = kwargs.get('collections')
        top_k = kwargs.get('top_k')
        similarity_threshold = kwargs.get('similarity_threshold')

        try:
            # 获取RAG服务
            rag_service = get_configurable_rag_service(self.config)
            
            if not rag_service.is_available():
                return """❌ RAG服务不可用。

可能的原因：
1. RAG功能未启用（rag_enabled=false）
2. 没有可用的文档集合
3. ChromaDB服务未正常启动

建议：
1. 检查配置中的rag_enabled设置
2. 使用vector_generation工具创建文档集合
3. 确保已加载文档到集合中"""
            
            # 执行检索
            results = await rag_service.search(
                query=query,
                collection_names=collections,
                top_k=top_k,
                similarity_threshold=similarity_threshold
            )
            
            if not results:
                active_collections = rag_service.get_active_collections()
                return f"""📝 未找到与查询 '{query}' 相关的信息。

当前活跃集合: {', '.join(active_collections) if active_collections else '无'}

建议：
1. 尝试使用不同的关键词重新搜索
2. 降低相似度阈值
3. 检查是否有相关文档已加载到集合中"""
            
            # 格式化返回结果
            formatted_results = []
            formatted_results.append(f"🔍 **检索查询**: {query}")
            formatted_results.append(f"📊 **找到 {len(results)} 个相关文档**:\n")

            for i, result in enumerate(results, 1):
                content = result['content']
                collection = result['collection']
                similarity = result['similarity']

                # 获取元数据信息用于来源标记
                metadata = result.get('metadata', {})
                file_name = metadata.get('file_name', f'文档{i}')
                source = metadata.get('source', file_name)

                # 创建RAG来源标记
                rag_source_tag = f"[RAG-SOURCE: {collection} | {source}]"

                # 文档标题
                formatted_results.append(f"📄 **文档 {i}** (集合: {collection})")
                if similarity is not None:
                    formatted_results.append(f"   🎯 相似度: {similarity:.3f}")
                else:
                    formatted_results.append("   🎯 相似度: N/A")

                # 可选显示元数据
                if self.config.rag_retrieval_config.include_metadata and 'metadata' in result:
                    chunk_index = metadata.get('chunk_index', 0)

                    formatted_results.append(f"   📁 来源: {source}")
                    if chunk_index is not None:
                        formatted_results.append(f"   📑 文档块: {chunk_index + 1}")

                # 文档内容（在末尾添加RAG来源标记）
                formatted_results.append(f"   📝 **内容**:")
                formatted_results.append(f"   {content} {rag_source_tag}\n")
            
            # 添加检索统计信息
            formatted_results.append("---")
            formatted_results.append(f"🔧 **检索配置**:")
            formatted_results.append(f"   - 返回数量: {top_k or self.config.rag_retrieval_config.default_top_k}")
            formatted_results.append(f"   - 相似度阈值: {similarity_threshold or self.config.rag_retrieval_config.similarity_threshold}")
            if collections:
                formatted_results.append(f"   - 搜索集合: {', '.join(collections)}")
            else:
                formatted_results.append(f"   - 搜索集合: 所有活跃集合")
            
            return "\n".join(formatted_results)
            
        except Exception as e:
            raise RAGRetrievalError(str(e)) from e


class DocumentSearchTool(BaseTool):
    """文档搜索工具 - 在特定文档中搜索信息"""
    
    name: str = "document_search"
    description: str = """在特定文档或文档类型中搜索信息。

这个工具适用于：
- 在特定文档中查找信息
- 按文档类型过滤搜索结果
- 精确定位文档内容

参数说明:
- query: 搜索查询内容
- document_filter: 文档过滤条件（文档名称、类型等）
"""
    
    def __init__(self, config: Configuration, **kwargs):
        super().__init__(**kwargs)
        object.__setattr__(self, 'config', config)
    
    def _run(self, **kwargs) -> str:
        """同步执行"""
        return "请使用异步版本"

    async def _arun(self, **kwargs) -> str:
        """异步执行文档搜索"""
        # 提取参数
        query = kwargs.get('query', '')
        document_filter = kwargs.get('document_filter')
        try:
            # 获取RAG服务
            rag_service = get_configurable_rag_service(self.config)
            
            if not rag_service.is_available():
                return "❌ RAG服务不可用，请检查配置。"
            
            # 执行基础检索
            results = await rag_service.search(
                query=query,
                top_k=self.config.rag_retrieval_config.default_top_k * 2  # 获取更多结果用于过滤
            )
            
            # 应用文档过滤
            if document_filter and results:
                filtered_results = []
                filter_lower = document_filter.lower()
                
                for result in results:
                    metadata = result.get('metadata', {})
                    source = metadata.get('source', '').lower()
                    file_name = metadata.get('file_name', '').lower()
                    
                    # 检查过滤条件
                    if (filter_lower in source or 
                        filter_lower in file_name or
                        filter_lower in result['content'].lower()):
                        filtered_results.append(result)
                
                results = filtered_results[:self.config.rag_retrieval_config.default_top_k]
            
            if not results:
                return f"📝 未找到匹配查询 '{query}' 和过滤条件 '{document_filter}' 的文档。"
            
            # 格式化结果
            formatted_results = []
            formatted_results.append(f"🔍 **文档搜索**: {query}")
            if document_filter:
                formatted_results.append(f"🔧 **过滤条件**: {document_filter}")
            formatted_results.append(f"📊 **找到 {len(results)} 个匹配文档**:\n")
            
            for i, result in enumerate(results, 1):
                content = result['content']
                metadata = result.get('metadata', {})
                file_name = metadata.get('file_name', '未知文件')
                similarity = result['similarity']
                collection = result.get('collection', '未知集合')

                # 获取来源信息
                source = metadata.get('source', file_name)

                # 创建RAG来源标记
                rag_source_tag = f"[RAG-SOURCE: {collection} | {source}]"

                formatted_results.append(f"📄 **文档 {i}**: {file_name}")
                formatted_results.append(f"   🎯 相似度: {similarity:.3f}")
                formatted_results.append(f"   📝 内容: {content} {rag_source_tag}\n")
            
            return "\n".join(formatted_results)
            
        except Exception as e:
            return f"❌ 文档搜索失败: {str(e)}"


def create_configurable_vector_search_tool(config: Configuration) -> BaseTool:
    """创建可配置的向量检索工具"""
    return ConfigurableVectorSearchTool(config)


def create_document_search_tool(config: Configuration) -> BaseTool:
    """创建文档搜索工具"""
    return DocumentSearchTool(config)


# 为了向后兼容，保留旧的函数名
def create_vector_search_tool(config: Configuration) -> BaseTool:
    """创建向量检索工具（向后兼容）"""
    return create_configurable_vector_search_tool(config)


def create_rag_tools(config: Configuration) -> List[BaseTool]:
    """创建所有RAG相关工具"""
    tools = []
    
    # 向量检索工具
    tools.append(create_configurable_vector_search_tool(config))
    
    # 文档搜索工具
    tools.append(create_document_search_tool(config))
    
    return tools
