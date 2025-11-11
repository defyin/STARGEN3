#!/usr/bin/env python3
"""
配置检查脚本
功能：验证环境变量配置和API连接
创建时间：2025-01-15
依赖说明：检查OpenAI API和Tavily API的配置状态
"""

import asyncio
import os

try:
    from logging_config import get_logger
except ImportError:  # pragma: no cover - fallback
    import logging

    def get_logger(name=None):
        logging.basicConfig(level=logging.INFO)
        return logging.getLogger(name)

from langchain.chat_models import init_chat_model
from tavily import AsyncTavilyClient

logger = get_logger(__name__)

# 设置环境变量
os.environ["OPENAI_API_BASE"] = 'https://xiaoai.plus/v1'  # 设置转发节点地址
os.environ["OPENAI_API_KEY"] = 'sk-EbsK7TIUvhjvUkNTNX9gW8RGD0gDHDPTBOknSuy57SkOkOhE'  # 设置API密钥
os.environ["TAVILY_API_KEY"] = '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'  # 设置Tavily API密钥

async def check_openai_connection():
    """检查OpenAI API连接"""
    try:
        logger.info("检查OpenAI API连接...")
        model = init_chat_model(
            model="openai:gpt-3.5-turbo",  # 使用gpt-3.5-turbo模型
            api_key=os.environ["OPENAI_API_KEY"],  # 使用环境变量中的API密钥
            max_tokens=100  # 限制token数量以节省成本
        )
        
        response = await model.ainvoke("Hello, this is a test message.")  # 发送测试消息
        logger.info("OpenAI API 连接成功，响应前100字符: %s...", response.content[:100])
        return True
    except Exception as e:
        logger.error("OpenAI API连接失败: %s", e, exc_info=True)
        return False

async def check_tavily_connection():
    """检查Tavily API连接"""
    try:
        logger.info("检查Tavily API连接...")
        client = AsyncTavilyClient(api_key=os.environ["TAVILY_API_KEY"])  # 创建Tavily客户端
        
        result = await client.search("test query", max_results=1)  # 执行测试搜索
        logger.info("Tavily API连接成功，返回结果数量: %d", len(result.get("results", [])))
        return True
    except Exception as e:
        logger.error("Tavily API连接失败: %s", e, exc_info=True)
        return False

def check_environment_variables():
    """检查环境变量配置"""
    logger.info("检查环境变量配置...")
    
    required_vars = {
        "OPENAI_API_BASE": os.environ.get("OPENAI_API_BASE"),  # 检查API基础地址
        "OPENAI_API_KEY": os.environ.get("OPENAI_API_KEY"),  # 检查API密钥
        "TAVILY_API_KEY": os.environ.get("TAVILY_API_KEY")  # 检查Tavily API密钥
    }
    
    all_set = True
    for var_name, var_value in required_vars.items():
        if var_value:
            logger.info("变量 %s 已配置（显示前缀）: %s...", var_name, var_value[:5])
        else:
            logger.warning("变量 %s 未设置", var_name)
            all_set = False
    
    return all_set

async def main():
    """主函数"""
    logger.info("开始配置检查")
    
    # 检查环境变量
    env_ok = check_environment_variables()  # 检查环境变量
    
    # 检查API连接
    openai_ok = await check_openai_connection()  # 检查OpenAI连接
    
    tavily_ok = await check_tavily_connection()  # 检查Tavily连接
    
    logger.info(
        "配置检查结果 | 环境变量: %s | OpenAI: %s | Tavily: %s",
        "正常" if env_ok else "异常",
        "正常" if openai_ok else "异常",
        "正常" if tavily_ok else "异常",
    )
    
    if env_ok and openai_ok and tavily_ok:
        logger.info("所有配置检查通过，系统可正常使用。")
    else:
        logger.warning("部分配置存在问题，请检查上述日志。")

if __name__ == "__main__":
    asyncio.run(main())  # 运行主函数
