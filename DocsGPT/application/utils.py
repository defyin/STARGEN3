"""
DocsGPT工具函数模块
功能：提供通用工具函数，包括令牌计数、文件名安全处理、数据验证等核心功能
创建时间：2024年
依赖：tiktoken令牌编码、Flask Web框架、hashlib哈希计算
"""
import hashlib  # 哈希计算库，用于生成数据摘要和校验
import os  # 操作系统接口，用于文件路径操作
import re  # 正则表达式库，用于字符串模式匹配
import uuid  # UUID生成器，用于创建唯一标识符

import tiktoken  # OpenAI的令牌编码库，用于计算文本的令牌数量
from flask import jsonify, make_response  # Flask响应处理，用于创建JSON响应
from werkzeug.utils import secure_filename  # Werkzeug安全文件名处理，防止路径遍历攻击

from application.core.settings import settings  # 应用配置设置，获取系统配置参数


# 全局变量 - 缓存tiktoken编码器实例，避免重复初始化
_encoding = None  # 编码器缓存变量，用于存储tiktoken编码器实例


def get_encoding():
    """
    获取tiktoken编码器的函数
    功能：获取或创建tiktoken编码器实例，使用单例模式提高性能
    返回：
        tiktoken编码器实例，用于令牌计数
    """
    global _encoding  # 声明使用全局变量
    if _encoding is None:  # 如果编码器尚未初始化
        _encoding = tiktoken.get_encoding("cl100k_base")  # 创建cl100k_base编码器，这是GPT-4使用的编码方式
    return _encoding  # 返回编码器实例


def get_gpt_model() -> str:
    """
    根据提供商获取合适的GPT模型名称
    功能：根据配置的LLM提供商返回对应的默认模型名称
    返回：
        str: 模型名称字符串
    """
    model_map = {  # 提供商到默认模型的映射表
        "openai": "gpt-4o-mini",  # OpenAI提供商使用gpt-4o-mini模型
        "anthropic": "claude-2",  # Anthropic提供商使用claude-2模型
        "groq": "llama3-8b-8192",  # Groq提供商使用llama3-8b-8192模型
        "novita": "deepseek/deepseek-r1",  # Novita提供商使用deepseek-r1模型
    }
    return settings.LLM_NAME or model_map.get(settings.LLM_PROVIDER, "")  # 优先使用配置的模型名，否则使用映射表中的默认模型


def safe_filename(filename):
    """
    创建安全文件名的函数，保留原始扩展名
    功能：使用secure_filename处理文件名，确保即使包含非拉丁字符也能返回合适的文件名
    参数：
        filename (str): 原始文件名
    返回：
        str: 可安全用于存储的文件名
    """
    if not filename:  # 如果文件名为空或None
        return str(uuid.uuid4())  # 返回UUID作为文件名
    _, extension = os.path.splitext(filename)  # 分离文件名和扩展名

    safe_name = secure_filename(filename)  # 使用Werkzeug的secure_filename处理文件名

    # 如果secure_filename只返回扩展名或空字符串（通常发生在非拉丁字符文件名）
    if not safe_name or safe_name == extension.lstrip("."):  # 检查是否只剩下扩展名
        return f"{str(uuid.uuid4())}{extension}"  # 使用UUID+原扩展名作为安全文件名
    return safe_name  # 返回处理后的安全文件名


def num_tokens_from_string(string: str) -> int:
    """
    计算字符串令牌数量的函数
    功能：使用tiktoken编码器计算给定字符串的令牌数量
    参数：
        string: 需要计算令牌数的字符串
    返回：
        int: 字符串的令牌数量
    """
    encoding = get_encoding()  # 获取tiktoken编码器实例
    if isinstance(string, str):  # 检查输入是否为字符串类型
        num_tokens = len(encoding.encode(string))  # 编码字符串并计算令牌数量
        return num_tokens  # 返回令牌数量
    else:
        return 0  # 非字符串类型返回0


def num_tokens_from_object_or_list(thing):
    """
    递归计算对象或列表中所有字符串的令牌数量
    功能：支持嵌套的列表、字典和字符串的令牌计数
    参数：
        thing: 要计算的对象（可以是列表、字典或字符串）
    返回：
        int: 总令牌数量
    """
    if isinstance(thing, list):  # 如果是列表类型
        return sum([num_tokens_from_object_or_list(x) for x in thing])  # 递归计算列表中每个元素的令牌数
    elif isinstance(thing, dict):  # 如果是字典类型
        return sum([num_tokens_from_object_or_list(x) for x in thing.values()])  # 递归计算字典中每个值的令牌数
    elif isinstance(thing, str):  # 如果是字符串类型
        return num_tokens_from_string(thing)  # 直接计算字符串令牌数
    else:
        return 0  # 其他类型返回0


def count_tokens_docs(docs):
    """
    计算文档列表的总令牌数量
    功能：将多个文档的内容合并后计算总令牌数
    参数：
        docs: 文档对象列表，每个文档应有page_content属性
    返回：
        int: 所有文档内容的总令牌数
    """
    docs_content = ""  # 初始化文档内容字符串
    for doc in docs:  # 遍历每个文档
        docs_content += doc.page_content  # 将文档内容添加到总内容中
    tokens = num_tokens_from_string(docs_content)  # 计算合并内容的令牌数
    return tokens  # 返回总令牌数


def check_required_fields(data, required_fields):
    """
    检查必需字段是否存在的函数
    功能：验证数据中是否包含所有必需的字段，如果缺失则返回错误响应
    参数：
        data: 要检查的数据字典
        required_fields: 必需字段名称列表
    返回：
        Flask响应对象（如果有缺失字段）或None（如果所有字段都存在）
    """
    missing_fields = [field for field in required_fields if field not in data]  # 找出缺失的字段
    if missing_fields:  # 如果有缺失的字段
        return make_response(  # 创建HTTP响应
            jsonify(  # 创建JSON响应体
                {
                    "success": False,  # 标记操作失败
                    "message": f"Missing required fields: {', '.join(missing_fields)}",  # 错误消息，列出缺失字段
                }
            ),
            400,  # HTTP 400 Bad Request状态码
        )
    return None  # 所有字段都存在时返回None


def validate_required_fields(data, required_fields):
    """
    验证必需字段存在性和非空性的函数
    功能：检查字段是否存在且不为空，比check_required_fields更严格
    参数：
        data: 要验证的数据字典
        required_fields: 必需字段名称列表
    返回：
        Flask响应对象（如果验证失败）或None（如果验证通过）
    """
    missing_fields = []  # 初始化缺失字段列表
    empty_fields = []  # 初始化空值字段列表

    for field in required_fields:  # 遍历每个必需字段
        if field not in data:  # 如果字段不存在
            missing_fields.append(field)  # 添加到缺失字段列表
        elif not data[field]:  # 如果字段存在但值为空（None、空字符串等）
            empty_fields.append(field)  # 添加到空值字段列表

    errors = []  # 初始化错误消息列表
    if missing_fields:  # 如果有缺失字段
        errors.append(f"Missing required fields: {', '.join(missing_fields)}")  # 添加缺失字段错误消息
    if empty_fields:  # 如果有空值字段
        errors.append(f"Empty values in required fields: {', '.join(empty_fields)}")  # 添加空值字段错误消息

    if errors:  # 如果有任何错误
        return make_response(  # 创建错误响应
            jsonify({"success": False, "message": " | ".join(errors)}), 400  # 合并所有错误消息
        )
    return None  # 验证通过时返回None


def get_hash(data):
    """
    生成数据MD5哈希值的函数
    功能：为给定数据生成MD5哈希值，用于数据完整性检查或缓存键生成
    参数：
        data: 要哈希的字符串数据
    返回：
        str: 十六进制格式的MD5哈希值
    """
    return hashlib.md5(data.encode(), usedforsecurity=False).hexdigest()  # 生成MD5哈希，usedforsecurity=False表示不用于安全目的


def limit_chat_history(history, max_token_limit=None, gpt_model="docsgpt"):
    """
    Limits chat history based on token count.
    Returns a list of messages that fit within the token limit.
    """
    from application.core.settings import settings

    max_token_limit = (
        max_token_limit
        if max_token_limit
        and max_token_limit
        < settings.LLM_TOKEN_LIMITS.get(gpt_model, settings.DEFAULT_MAX_HISTORY)
        else settings.LLM_TOKEN_LIMITS.get(gpt_model, settings.DEFAULT_MAX_HISTORY)
    )

    if not history:
        return []
    trimmed_history = []
    tokens_current_history = 0

    for message in reversed(history):
        tokens_batch = 0
        if "prompt" in message and "response" in message:
            tokens_batch += num_tokens_from_string(message["prompt"])
            tokens_batch += num_tokens_from_string(message["response"])
        if "tool_calls" in message:
            for tool_call in message["tool_calls"]:
                tool_call_string = f"Tool: {tool_call.get('tool_name')} | Action: {tool_call.get('action_name')} | Args: {tool_call.get('arguments')} | Response: {tool_call.get('result')}"
                tokens_batch += num_tokens_from_string(tool_call_string)
        if tokens_current_history + tokens_batch < max_token_limit:
            tokens_current_history += tokens_batch
            trimmed_history.insert(0, message)
        else:
            break
    return trimmed_history


def validate_function_name(function_name):
    """Validates if a function name matches the allowed pattern."""
    if not re.match(r"^[a-zA-Z0-9_-]+$", function_name):
        return False
    return True


def generate_image_url(image_path):
    strategy = getattr(settings, "URL_STRATEGY", "backend")
    if strategy == "s3":
        bucket_name = getattr(settings, "S3_BUCKET_NAME", "docsgpt-test-bucket")
        region_name = getattr(settings, "SAGEMAKER_REGION", "eu-central-1")
        return f"https://{bucket_name}.s3.{region_name}.amazonaws.com/{image_path}"
    else:
        base_url = getattr(settings, "API_URL", "http://localhost:7091")
        return f"{base_url}/api/images/{image_path}"
