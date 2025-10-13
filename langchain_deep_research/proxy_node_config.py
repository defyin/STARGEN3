#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
转发节点优化配置
功能：针对转发节点特性的专门配置和优化
创建时间：2025-09-17
依赖说明：适配转发节点的限制和特性
"""

# 转发节点优化配置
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
    print("🔧 转发节点优化建议:")
    print("=" * 50)
    print("1. ⏰ 超时设置:")
    print(f"   - 网页总结: {PROXY_NODE_CONFIG['timeouts']['webpage_summary']}秒")
    print(f"   - 研究压缩: {PROXY_NODE_CONFIG['timeouts']['research_compression']}秒")
    print(f"   - 最终报告: {PROXY_NODE_CONFIG['timeouts']['final_report']}秒")
    
    print("\n2. 📏 内容限制:")
    print(f"   - 网页内容: {PROXY_NODE_CONFIG['content_limits']['webpage_content']} 字符")
    print(f"   - 研究消息: {PROXY_NODE_CONFIG['content_limits']['research_message']} 字符")
    print(f"   - 总上下文: {PROXY_NODE_CONFIG['content_limits']['total_context']} 字符")
    
    print("\n3. 🔄 重试策略:")
    print(f"   - 最大重试: {PROXY_NODE_CONFIG['retry']['max_attempts']} 次")
    print(f"   - 退避因子: {PROXY_NODE_CONFIG['retry']['backoff_factor']}")
    
    print("\n4. 🛡️ 错误处理:")
    print("   - ✅ HTML错误页面检测")
    print("   - ✅ 沉默失败防护")
    print("   - ✅ 详细错误信息")
    
    print("\n5. 💡 使用建议:")
    print("   - 使用较短的研究主题")
    print("   - 避免过于复杂的查询")
    print("   - 监控转发节点状态")
    print("   - 必要时降低并发度")

if __name__ == "__main__":
    print("🚀 转发节点优化配置")
    print("=" * 60)
    
    # 显示优化建议
    print_proxy_optimization_tips()
    
    # 显示配置示例
    print("\n📋 优化配置示例:")
    config = get_optimized_config_for_proxy()
    
    print("```python")
    print("# 使用优化配置")
    print("from proxy_node_config import get_optimized_config_for_proxy")
    print("config = get_optimized_config_for_proxy()")
    print("```")
    
    print(f"\n✅ 配置已优化，包含 {len(config['configurable'])} 个参数")
