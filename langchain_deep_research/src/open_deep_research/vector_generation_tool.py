"""
向量生成工具模块
创建时间: 2025-01-15
依赖: langchain_core, pydantic, document_loader, rag_service
描述: 提供向量生成和文档管理工具，用于创建和管理RAG集合
"""

import os
from pydantic import BaseModel, Field
from langchain_core.tools import BaseTool
from typing import List, Optional, Type

from .document_loader import DocumentLoader, load_documents_to_rag
from .rag_service import get_rag_service
from .configuration import Configuration


class CreateCollectionTool(BaseModel):
    """创建RAG文档集合工具"""
    
    collection_name: str = Field(description="集合名称，用于标识文档类别")
    description: str = Field(description="集合描述")


class AddDocumentsTool(BaseModel):
    """向RAG集合添加文档工具"""
    
    collection_name: str = Field(description="目标集合名称")
    source_path: str = Field(description="文档源路径，可以是文件或目录")
    file_extensions: Optional[List[str]] = Field(
        default=['.txt', '.md'], 
        description="要处理的文件扩展名列表"
    )


class ListCollectionsTool(BaseModel):
    """列出所有RAG集合工具"""
    pass


class VectorGenerationInput(BaseModel):
    """向量生成工具输入参数"""

    action: str = Field(description="操作类型: create_collection, add_documents, list_collections")
    collection_name: Optional[str] = Field(default=None, description="集合名称")
    description: Optional[str] = Field(default=None, description="集合描述")
    embedding_model: Optional[str] = Field(default=None, description="嵌入模型")
    chunk_size: Optional[int] = Field(default=None, description="文档分块大小")
    source_path: Optional[str] = Field(default=None, description="文档源路径")
    file_extensions: Optional[List[str]] = Field(default=None, description="文件扩展名列表")


class VectorGenerationTool(BaseTool):
    """向量生成工具实现"""
    
    name: str = "vector_generation"
    description: str = """管理RAG向量集合和文档。

这个工具可以帮你：
- 创建新的文档集合
- 向集合添加文档
- 列出现有集合
- 管理文档库

支持的操作：
1. create_collection: 创建新集合
2. add_documents: 添加文档到集合
3. list_collections: 列出所有集合

使用示例：
- 创建集合: action="create_collection", collection_name="research_papers", description="学术论文集合"
- 添加文档: action="add_documents", collection_name="research_papers", source_path="./docs/"
- 列出集合: action="list_collections"
"""
    
    args_schema: Type[BaseModel] = VectorGenerationInput

    def __init__(self, config: Configuration, **kwargs):
        super().__init__(**kwargs)
        object.__setattr__(self, 'config', config)
    
    def _run(self, action: str, **kwargs) -> str:
        """同步执行"""
        return "请使用异步版本"
    
    async def _arun(self, action: str, **kwargs) -> str:
        """异步执行向量生成操作"""
        try:
            if action == "create_collection":
                return await self._create_collection(**kwargs)
            elif action == "add_documents":
                return await self._add_documents(**kwargs)
            elif action == "list_collections":
                return await self._list_collections()
            else:
                return f"""❌ 不支持的操作: {action}

支持的操作：
- create_collection: 创建新集合
- add_documents: 添加文档到集合  
- list_collections: 列出所有集合

请使用正确的操作名称。"""
                
        except Exception as e:
            return f"❌ 向量生成操作失败: {str(e)}"
    
    async def _create_collection(self, **kwargs) -> str:
        """创建集合"""
        return (
            "ℹ️ 集合管理功能已由DocsGPT后台统一维护，请在Web应用中完成知识库操作。"
        )

        collection_name = kwargs.get('collection_name')
        description = kwargs.get('description', '')
        
        if not collection_name:
            return "❌ 缺少必需参数: collection_name"
        
        try:
            # 创建集合目录
            collection_path = os.path.join(
                self.config.rag_data_path, 
                "vectors", 
                "collections", 
                collection_name
            )
            os.makedirs(collection_path, exist_ok=True)
            
            # 创建文档目录
            doc_path = os.path.join(
                self.config.rag_data_path,
                "documents",
                collection_name
            )
            os.makedirs(doc_path, exist_ok=True)
            
            # 初始化RAG服务（这会创建ChromaDB）
            rag_service = get_rag_service(self.config)
            
            if rag_service.is_available():
                return f"""✅ 成功创建集合 '{collection_name}'

📁 集合信息:
   - 名称: {collection_name}
   - 描述: {description}
   - 向量存储路径: {collection_path}
   - 文档存储路径: {doc_path}

📝 下一步:
   使用 add_documents 操作向集合添加文档
   
示例:
   action="add_documents", collection_name="{collection_name}", source_path="./your_documents/"
"""
            else:
                return f"❌ 创建集合 '{collection_name}' 失败：ChromaDB初始化失败"
                
        except Exception as e:
            return f"❌ 创建集合 '{collection_name}' 失败: {str(e)}"
    
    async def _add_documents(self, **kwargs) -> str:
        """添加文档"""
        return (
            "ℹ️ 文档导入请通过DocsGPT的资料上传流程完成，此处暂不支持直接写入。"
        )

        collection_name = kwargs.get('collection_name')
        source_path = kwargs.get('source_path')
        file_extensions = kwargs.get('file_extensions', ['.txt', '.md', '.py', '.js', '.html', '.css'])
        
        if not collection_name:
            return "❌ 缺少必需参数: collection_name"
        
        if not source_path:
            return "❌ 缺少必需参数: source_path"
        
        if not os.path.exists(source_path):
            return f"❌ 路径不存在: {source_path}"
        
        try:
            # 获取集合路径
            collection_path = os.path.join(
                self.config.rag_data_path,
                "vectors",
                "collections", 
                collection_name
            )
            
            if not os.path.exists(collection_path):
                return f"""❌ 集合 '{collection_name}' 不存在

请先创建集合:
   action="create_collection", collection_name="{collection_name}", description="集合描述"
"""
            
            # 获取RAG服务
            rag_service = get_rag_service(self.config)
            
            if not rag_service.is_available():
                return f"❌ 集合 '{collection_name}' 的RAG服务不可用"
            
            # 加载文档
            loader = DocumentLoader(
                chunk_size=self.config.rag_retrieval_config.max_content_length,
                chunk_overlap=200
            )
            
            if os.path.isfile(source_path):
                documents = loader.load_text_file(source_path)
                source_type = "文件"
            elif os.path.isdir(source_path):
                documents = loader.load_directory(source_path, file_extensions)
                source_type = "目录"
            else:
                return f"❌ 无效的源路径: {source_path}"
            
            if not documents:
                return f"""❌ 未找到可处理的文档

检查项目:
1. 路径是否正确: {source_path}
2. 文件扩展名是否支持: {file_extensions}
3. 文件是否可读

支持的文件类型: {', '.join(file_extensions)}
"""
            
            # 提取内容和元数据
            contents = [doc['content'] for doc in documents]
            metadatas = [doc['metadata'] for doc in documents]
            
            # 添加到集合
            success = rag_service.add_documents(contents, metadatas, collection_name)
            
            if success:
                # 统计信息
                total_chars = sum(len(content) for content in contents)
                avg_chunk_size = total_chars / len(contents) if contents else 0
                
                # 文件类型统计
                file_types = {}
                for metadata in metadatas:
                    ext = metadata.get('file_extension', 'unknown')
                    file_types[ext] = file_types.get(ext, 0) + 1
                
                file_type_summary = ', '.join([f"{ext}: {count}" for ext, count in file_types.items()])
                
                return f"""✅ 成功向集合 '{collection_name}' 添加文档

📊 处理统计:
   - 源类型: {source_type}
   - 源路径: {source_path}
   - 文档块数: {len(documents)}
   - 总字符数: {total_chars:,}
   - 平均块大小: {avg_chunk_size:.0f} 字符
   - 文件类型: {file_type_summary}

🔍 现在可以使用 vector_search 工具检索这些文档了！

示例检索:
   query="你的搜索问题", collections=["{collection_name}"]
"""
            else:
                return f"❌ 向集合 '{collection_name}' 添加文档失败"
                
        except Exception as e:
            return f"❌ 添加文档失败: {str(e)}"
    
    async def _list_collections(self) -> str:
        """列出集合"""

        active = list(self.config.rag_active_collections or [])
        if not active:
            return "ℹ️ 当前未配置任何RAG集合，请在DocsGPT的资料库页面选择知识源。"

        lines = ["📚 **当前可用集合列表**:"]
        for name in active:
            lines.append(f"- {name}")
        lines.append("")
        lines.append("💡 提示：集合内容由DocsGPT维护，如需更新请在Web应用中进行。")
        return "\n".join(lines)


def create_vector_generation_tool(config: Configuration) -> BaseTool:
    """创建向量生成工具"""
    return VectorGenerationTool(config)
