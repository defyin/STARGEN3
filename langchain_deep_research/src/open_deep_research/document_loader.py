"""
文档加载器模块
创建时间: 2025-01-15
依赖: pathlib, os
描述: 处理各种格式的文档，进行分块和元数据提取
"""

import hashlib
import os
import re
from pathlib import Path
from typing import Dict, List

try:
    from logging_config import get_logger
except ImportError:  # pragma: no cover - fallback for standalone use
    import logging

    def get_logger(name=None):
        logging.basicConfig(level=logging.INFO)
        return logging.getLogger(name)


logger = get_logger(__name__)

from .rag_service import get_rag_service


class DocumentLoader:
    """文档加载器 - 处理各种格式的文档"""
    
    def __init__(self, chunk_size: int = 1000, chunk_overlap: int = 200):
        """
        初始化文档加载器
        
        Args:
            chunk_size: 分块大小
            chunk_overlap: 分块重叠大小
        """
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
    
    def load_text_file(self, file_path: str) -> List[Dict]:
        """
        加载文本文件
        
        Args:
            file_path: 文件路径
            
        Returns:
            文档块列表，每个块包含content和metadata
        """
        try:
            # 尝试不同的编码
            encodings = ['utf-8', 'gbk', 'gb2312', 'latin-1']
            content = None
            
            for encoding in encodings:
                try:
                    with open(file_path, 'r', encoding=encoding) as f:
                        content = f.read()
                    break
                except UnicodeDecodeError:
                    continue
            
            if content is None:
                logger.error("无法读取文件 %s：编码问题", file_path)
                return []
            
            # 文档分块
            chunks = self._chunk_text(content)
            
            # 生成文档块信息
            documents = []
            for i, chunk in enumerate(chunks):
                documents.append({
                    'content': chunk,
                    'metadata': {
                        'source': file_path,
                        'file_name': os.path.basename(file_path),
                        'chunk_index': i,
                        'total_chunks': len(chunks),
                        'file_size': len(content),
                        'chunk_size': len(chunk)
                    }
                })
            
            logger.info("成功加载文件 %s，生成 %d 个文档块", file_path, len(chunks))
            return documents
            
        except Exception as e:
            logger.error("加载文件 %s 失败: %s", file_path, e, exc_info=True)
            return []
    
    def load_directory(
        self, 
        dir_path: str, 
        extensions: List[str] = ['.txt', '.md', '.py', '.js', '.html', '.css']
    ) -> List[Dict]:
        """
        加载目录中的所有文档
        
        Args:
            dir_path: 目录路径
            extensions: 支持的文件扩展名列表
            
        Returns:
            所有文档块列表
        """
        documents = []
        dir_path = Path(dir_path)
        
        if not dir_path.exists():
            logger.error("目录不存在: %s", dir_path)
            return []
        
        # 递归查找文件
        for ext in extensions:
            for file_path in dir_path.glob(f"**/*{ext}"):
                if file_path.is_file():
                    file_docs = self.load_text_file(str(file_path))
                    documents.extend(file_docs)
        
        logger.info("成功加载目录 %s，共 %d 个文档块", dir_path, len(documents))
        return documents
    
    def _chunk_text(self, text: str) -> List[str]:
        """
        文本分块 - 智能分块策略
        
        Args:
            text: 原始文本
            
        Returns:
            文本块列表
        """
        if len(text) <= self.chunk_size:
            return [text.strip()] if text.strip() else []
        
        chunks = []
        start = 0
        
        while start < len(text):
            end = start + self.chunk_size
            
            # 如果不是最后一块，尝试在合适的位置分割
            if end < len(text):
                # 优先在段落边界分割
                paragraph_break = text.rfind('\n\n', start, end)
                if paragraph_break > start:
                    end = paragraph_break + 2
                else:
                    # 其次在句号处分割
                    sentence_break = text.rfind('。', start, end)
                    if sentence_break > start:
                        end = sentence_break + 1
                    else:
                        # 最后在句号（英文）处分割
                        sentence_break = text.rfind('.', start, end)
                        if sentence_break > start:
                            end = sentence_break + 1
            
            # 提取文本块
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            
            # 计算下一个起始位置（考虑重叠）
            if end >= len(text):
                break
            start = max(start + 1, end - self.chunk_overlap)
        
        return chunks
    
    def _extract_metadata(self, file_path: str, content: str) -> Dict:
        """
        提取文档元数据
        
        Args:
            file_path: 文件路径
            content: 文件内容
            
        Returns:
            元数据字典
        """
        file_path = Path(file_path)
        
        metadata = {
            'source': str(file_path),
            'file_name': file_path.name,
            'file_extension': file_path.suffix,
            'file_size': len(content),
            'word_count': len(content.split()),
            'char_count': len(content)
        }
        
        # 尝试提取标题（第一行或Markdown标题）
        lines = content.split('\n')
        if lines:
            first_line = lines[0].strip()
            if first_line:
                # Markdown标题
                if first_line.startswith('#'):
                    metadata['title'] = first_line.lstrip('#').strip()
                else:
                    # 普通标题（取前50个字符）
                    metadata['title'] = first_line[:50]
        
        # 提取关键词（简单实现）
        keywords = self._extract_keywords(content)
        if keywords:
            metadata['keywords'] = keywords
        
        return metadata
    
    def _extract_keywords(self, content: str, max_keywords: int = 10) -> List[str]:
        """
        提取关键词（简单实现）
        
        Args:
            content: 文本内容
            max_keywords: 最大关键词数量
            
        Returns:
            关键词列表
        """
        # 简单的关键词提取：找出长度大于2的词汇，按频率排序
        words = re.findall(r'\b\w{3,}\b', content.lower())
        
        # 过滤常见停用词
        stopwords = {
            'the', 'and', 'for', 'are', 'but', 'not', 'you', 'all', 'can', 'had', 'her', 'was', 'one', 'our', 'out', 'day', 'get', 'has', 'him', 'his', 'how', 'man', 'new', 'now', 'old', 'see', 'two', 'way', 'who', 'boy', 'did', 'its', 'let', 'put', 'say', 'she', 'too', 'use',
            '的', '了', '在', '是', '我', '有', '和', '就', '不', '人', '都', '一', '一个', '上', '也', '很', '到', '说', '要', '去', '你', '会', '着', '没有', '看', '好', '自己', '这', '那', '来', '用', '他', '时候', '可以', '下', '把', '还', '多', '没', '为', '又', '可', '家', '学', '只', '以', '主', '会', '样', '年', '想', '生活', '同', '能', '而', '过', '做', '大', '这样', '我们', '现在', '后', '没', '什么', '实际', '如果', '知道', '这个', '怎么', '因为', '同时', '或者'
        }
        
        # 统计词频
        word_freq = {}
        for word in words:
            if word not in stopwords and len(word) > 2:
                word_freq[word] = word_freq.get(word, 0) + 1
        
        # 按频率排序并返回前N个
        sorted_words = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)
        return [word for word, freq in sorted_words[:max_keywords]]


def load_documents_to_rag(
    source_path: str, 
    collection_name: str = "default",
    rag_service=None,
    chunk_size: int = 1000,
    chunk_overlap: int = 200
) -> bool:
    """
    加载文档到RAG系统的便捷函数
    
    Args:
        source_path: 文档源路径（文件或目录）
        collection_name: 目标集合名称
        rag_service: RAG服务实例，None则使用默认
        chunk_size: 分块大小
        chunk_overlap: 分块重叠
        
    Returns:
        是否成功
    """
    if rag_service is None:
        rag_service = get_rag_service()
    
    # 创建文档加载器
    loader = DocumentLoader(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    
    # 加载文档
    if os.path.isfile(source_path):
        documents = loader.load_text_file(source_path)
    elif os.path.isdir(source_path):
        documents = loader.load_directory(source_path)
    else:
        logger.error("路径不存在: %s", source_path)
        return False
    
    if not documents:
        logger.warning("未找到可加载的文档")
        return False
    
    # 提取文档内容和元数据
    contents = [doc['content'] for doc in documents]
    metadatas = [doc['metadata'] for doc in documents]
    
    # 添加到向量库
    success = rag_service.add_documents(contents, metadatas, collection_name)
    
    if success:
        total_chars = sum(len(content) for content in contents)
        avg_chunk_size = total_chars / len(contents) if contents else 0
        logger.info(
            "成功加载 %d 个文档块到集合 '%s' (总字符数=%s, 平均块大小=%0.0f)",
            len(documents),
            collection_name,
            f"{total_chars:,}",
            avg_chunk_size,
        )
    else:
        logger.error("文档加载失败")
    
    return success


def create_sample_documents(data_path: str = "./data/documents"):
    """
    创建示例文档用于测试
    
    Args:
        data_path: 文档存储路径
    """
    os.makedirs(data_path, exist_ok=True)
    
    # 示例文档1：技术文档
    tech_doc = """# 人工智能技术概述

人工智能（Artificial Intelligence，AI）是计算机科学的一个分支，旨在创建能够执行通常需要人类智能的任务的系统。

## 机器学习

机器学习是人工智能的一个子领域，专注于开发能够从数据中学习和改进的算法。主要类型包括：

1. 监督学习：使用标记数据训练模型
2. 无监督学习：从未标记数据中发现模式
3. 强化学习：通过与环境交互学习最优策略

## 深度学习

深度学习是机器学习的一个分支，使用多层神经网络来模拟人脑的工作方式。它在图像识别、自然语言处理和语音识别等领域取得了突破性进展。

## 应用领域

人工智能技术广泛应用于：
- 自动驾驶汽车
- 医疗诊断
- 金融风险评估
- 智能推荐系统
- 语音助手
"""
    
    # 示例文档2：研究报告
    research_doc = """# RAG技术研究报告

检索增强生成（Retrieval-Augmented Generation，RAG）是一种结合信息检索和文本生成的AI技术。

## 技术原理

RAG系统通过以下步骤工作：

1. 文档索引：将知识库文档转换为向量表示
2. 查询检索：根据用户查询检索相关文档
3. 上下文生成：将检索到的文档作为上下文
4. 答案生成：基于上下文生成最终答案

## 优势

- 提高答案的准确性和相关性
- 减少模型幻觉问题
- 支持实时知识更新
- 可解释性强

## 挑战

- 检索质量直接影响生成效果
- 需要高质量的知识库
- 计算成本较高
- 多模态信息处理复杂

## 应用场景

RAG技术适用于：
- 问答系统
- 文档助手
- 知识管理
- 客户服务
- 研究辅助
"""
    
    # 保存示例文档
    with open(f"{data_path}/ai_overview.txt", "w", encoding="utf-8") as f:
        f.write(tech_doc)
    
    with open(f"{data_path}/rag_research.txt", "w", encoding="utf-8") as f:
        f.write(research_doc)
    
    logger.info("已创建示例文档到 %s", data_path)
    logger.info("   - ai_overview.txt: 人工智能技术概述")
    logger.info("   - rag_research.txt: RAG技术研究报告")
