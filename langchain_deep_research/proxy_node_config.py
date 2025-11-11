#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
转发节点优化配置
功能：针对转发节点特性的专门配置和优化
创建时间：2025-09-17
依赖说明：适配转发节点的限制和特性
"""

# 转发节点优化配置
try:
    from logging_config import get_logger
except ImportError:  # pragma: no cover
    import logging

    def get_logger(name=None):
        logging.basicConfig(level=logging.INFO)
        return logging.getLogger(name)

logger = get_logger(__name__)
PROXY_NODE_CONFIG = {
    # 超时设置 - 适配转发节点的实际限制
    "timeouts": {
        "webpage_summary": 30,      # 网页总结超时（从60秒降到30秒）
        "research_compression": 45,  # 研究压缩超时（新增）
        "final_report": 60,         # 最终报告超时
        "single_request": 30,       # 单个请求超时
    },
    
    # 内容长度限制 - 避免超过转发节点的token限制
    "content_limits": {
        "webpage_content": 8000,    # 网页内容最大长度
        "research_message": 6000,   # 研究消息最大长度
        "total_context": 15000,     # 总上下文最大长度
    },
    
    # 重试策略 - 适配转发节点的不稳定性
    "retry": {
        "max_attempts": 3,          # 最大重试次数
        "backoff_factor": 1.5,      # 退避因子
        "initial_delay": 1.0,       # 初始延迟
    },
    
    # 模型配置 - 针对转发节点优化
    "model_settings": {
        "max_tokens_per_request": 4000,  # 单次请求最大token
        "temperature": 0.7,              # 温度设置
        "top_p": 0.9,                   # Top-p设置
    },
    
    # 错误处理配置
    "error_handling": {
        "detect_html_errors": True,      # 检测HTML错误页面
        "silent_failure_prevention": True,  # 防止沉默失败
        "detailed_error_messages": True,    # 详细错误信息
    }
}

def get_optimized_config_for_proxy():
    """获取针对转发节点优化的配置"""
    return {
        "configurable": {
            # 基础模型配置
            "research_model": "openai:gemini-2.5-flash",
            "research_model_max_tokens": PROXY_NODE_CONFIG["model_settings"]["max_tokens_per_request"],
            
            "final_report_model": "openai:gemini-2.5-flash", 
            "final_report_model_max_tokens": PROXY_NODE_CONFIG["model_settings"]["max_tokens_per_request"],
            
            "summarization_model": "openai:gemini-2.5-flash",
            "summarization_model_max_tokens": PROXY_NODE_CONFIG["model_settings"]["max_tokens_per_request"],
            
            "compression_model": "openai:gemini-2.5-flash",
            "compression_model_max_tokens": PROXY_NODE_CONFIG["model_settings"]["max_tokens_per_request"],
            
            # 搜索配置
            "search_api": "tavily",
            
            # RAG配置
            "rag_enabled": True,
            "rag_data_path": "./data",
            "rag_embedding_provider": "openai",
            "rag_embedding_model": "text-embedding-3-large",
            "rag_embedding_api_base": "https://xiaoai.plus/v1",
            "rag_embedding_dimensions": 3072,
            "rag_active_collections": [
                "知识库最终版，已检查.txt",
                "指导原则未废止.txt",
                "test_txt.txt",
            ],
            
            # 转发节点优化配置
            "rag_retrieval_config": {
                "similarity_threshold": 0.3,  # 适中的相似度阈值
                "default_top_k": 3,           # 减少检索数量
                "max_content_length": PROXY_NODE_CONFIG["content_limits"]["research_message"],
                "include_metadata": True
            }
        }
    }

def print_proxy_optimization_tips():
    """打印转发节点优化建议"""
    logger.info("🔧 转发节点优化建议:")
    logger.info("=" * 50)
    logger.info(
        "1. ⏰ 超时设置:\n   - 网页总结: %s秒\n   - 研究压缩: %s秒\n   - 最终报告: %s秒",
        PROXY_NODE_CONFIG["timeouts"]["webpage_summary"],
        PROXY_NODE_CONFIG["timeouts"]["research_compression"],
        PROXY_NODE_CONFIG["timeouts"]["final_report"],
    )
    logger.info(
        "2. 📏 内容限制:\n   - 网页内容: %s 字符\n   - 研究消息: %s 字符\n   - 总上下文: %s 字符",
        PROXY_NODE_CONFIG["content_limits"]["webpage_content"],
        PROXY_NODE_CONFIG["content_limits"]["research_message"],
        PROXY_NODE_CONFIG["content_limits"]["total_context"],
    )
    logger.info(
        "3. 🔄 重试策略:\n   - 最大重试: %s 次\n   - 退避因子: %s",
        PROXY_NODE_CONFIG["retry"]["max_attempts"],
        PROXY_NODE_CONFIG["retry"]["backoff_factor"],
    )
    logger.info("4. 🛡️ 错误处理: ✅ HTML错误页面检测 ✅ 沉默失败防护 ✅ 详细错误信息")
    logger.info(
        "5. 💡 使用建议:\n   - 使用较短的研究主题\n   - 避免过于复杂的查询\n   - 监控转发节点状态\n   - 必要时降低并发度"
    )

if __name__ == "__main__":
    logger.info("🚀 转发节点优化配置")
    logger.info("=" * 60)
    print_proxy_optimization_tips()
    config = get_optimized_config_for_proxy()
    logger.info(
        "📋 优化配置示例:\n```python\nfrom proxy_node_config import get_optimized_config_for_proxy\nconfig = get_optimized_config_for_proxy()\n```"
    )
    logger.info("✅ 配置已优化，包含 %d 个参数", len(config["configurable"]))
