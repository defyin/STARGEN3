#!/usr/bin/env python3
"""
配置检查脚本
功能：验证环境变量配置和API连接
创建时间：2025-01-15
依赖说明：检查OpenAI API和Tavily API的配置状态
"""

import os
import asyncio
from langchain.chat_models import init_chat_model
from tavily import AsyncTavilyClient

# 设置环境变量
os.environ["OPENAI_API_BASE"] = 'https://xiaoai.plus/v1'  # 设置转发节点地址
os.environ["OPENAI_API_KEY"] = 'sk-EbsK7TIUvhjvUkNTNX9gW8RGD0gDHDPTBOknSuy57SkOkOhE'  # 设置API密钥
os.environ["TAVILY_API_KEY"] = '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'  # 设置Tavily API密钥

async def check_openai_connection():
    """检查OpenAI API连接"""
    try:
        print("🔍 检查OpenAI API连接...")
        model = init_chat_model(
            model="openai:gpt-3.5-turbo",  # 使用gpt-3.5-turbo模型
            api_key=os.environ["OPENAI_API_KEY"],  # 使用环境变量中的API密钥
            max_tokens=100  # 限制token数量以节省成本
        )
        
        response = await model.ainvoke("Hello, this is a test message.")  # 发送测试消息
        print(f"✅ OpenAI API连接成功")
        print(f"📝 响应内容: {response.content[:100]}...")  # 打印响应内容前100字符
        return True
    except Exception as e:
        print(f"❌ OpenAI API连接失败: {str(e)}")  # 打印错误信息
        return False

async def check_tavily_connection():
    """检查Tavily API连接"""
    try:
        print("🔍 检查Tavily API连接...")
        client = AsyncTavilyClient(api_key=os.environ["TAVILY_API_KEY"])  # 创建Tavily客户端
        
        result = await client.search("test query", max_results=1)  # 执行测试搜索
        print(f"✅ Tavily API连接成功")
        print(f"📊 搜索结果数量: {len(result.get('results', []))}")  # 打印搜索结果数量
        return True
    except Exception as e:
        print(f"❌ Tavily API连接失败: {str(e)}")  # 打印错误信息
        return False

def check_environment_variables():
    """检查环境变量配置"""
    print("🔧 检查环境变量配置...")
    
    required_vars = {
        "OPENAI_API_BASE": os.environ.get("OPENAI_API_BASE"),  # 检查API基础地址
        "OPENAI_API_KEY": os.environ.get("OPENAI_API_KEY"),  # 检查API密钥
        "TAVILY_API_KEY": os.environ.get("TAVILY_API_KEY")  # 检查Tavily API密钥
    }
    
    all_set = True
    for var_name, var_value in required_vars.items():
        if var_value:
            print(f"✅ {var_name}: {var_value[:20]}...")  # 打印变量名和值的前20字符
        else:
            print(f"❌ {var_name}: 未设置")  # 打印未设置的变量
            all_set = False
    
    return all_set

async def main():
    """主函数"""
    print("🧪 开始配置检查")
    print("=" * 50)
    
    # 检查环境变量
    env_ok = check_environment_variables()  # 检查环境变量
    print()
    
    # 检查API连接
    openai_ok = await check_openai_connection()  # 检查OpenAI连接
    print()
    
    tavily_ok = await check_tavily_connection()  # 检查Tavily连接
    print()
    
    print("=" * 50)
    print("📋 配置检查结果:")
    print(f"🔧 环境变量配置: {'✅ 正常' if env_ok else '❌ 异常'}")
    print(f"🤖 OpenAI API: {'✅ 正常' if openai_ok else '❌ 异常'}")
    print(f"🔍 Tavily API: {'✅ 正常' if tavily_ok else '❌ 异常'}")
    
    if env_ok and openai_ok and tavily_ok:
        print("\n🎉 所有配置检查通过！")
        print("✅ 转发节点配置完全兼容")
        print("✅ gpt-3.5-turbo模型可以正常使用")
        print("✅ Tavily搜索API工作正常")
        print("📝 结论：无需修改主逻辑代码，仅通过环境变量配置即可实现兼容")
    else:
        print("\n⚠️ 部分配置存在问题，请检查相关设置")

if __name__ == "__main__":
    asyncio.run(main())  # 运行主函数
