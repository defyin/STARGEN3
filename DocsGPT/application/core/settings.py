"""
DocsGPT应用程序配置设置模块
功能：定义所有应用程序配置参数，支持环境变量和.env文件
创建时间：2024年
依赖：pydantic-settings用于配置管理
"""
import os  # 操作系统接口，用于路径操作
from pathlib import Path  # 现代路径处理库
from typing import Optional  # 类型提示，表示可选类型

from pydantic_settings import BaseSettings  # Pydantic设置基类，支持环境变量自动加载

# 获取应用程序根目录路径
current_dir = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 向上三级目录到项目根目录
)


class Settings(BaseSettings):
    """
    DocsGPT应用程序配置类
    功能：定义所有配置参数，支持从环境变量和.env文件自动加载
    """

    # 认证配置
    AUTH_TYPE: Optional[str] = "user_login"  # 认证类型：user_login启用完整用户管理系统

    # 大语言模型配置
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "docsgpt")
    LLM_NAME: Optional[str] = os.getenv("LLM_NAME")
    EMBEDDINGS_NAME: str = os.getenv(
        "EMBEDDINGS_NAME", "huggingface_sentence-transformers/all-mpnet-base-v2"
    )
    DOCSGPT_PUBLIC_API_KEY: str = os.getenv(
        "DOCSGPT_PUBLIC_API_KEY", "sk-docsgpt-public"
    )
    DOCSGPT_PUBLIC_BASE_URL: str = os.getenv(
        "DOCSGPT_PUBLIC_BASE_URL", "https://oai.arc53.com"
    )
    DOCSGPT_PUBLIC_EMBEDDING_MODEL: str = os.getenv(
        "DOCSGPT_PUBLIC_EMBEDDING_MODEL", "text-embedding-ada-002"
    )
    CHAT_FALLBACK_LLM_API_KEY: Optional[str] = os.getenv(
        "CHAT_FALLBACK_LLM_API_KEY", "sk-EbsK7TIUvhjvUkNTNX9gW8RGD0gDHDPTBOknSuy57SkOkOhE"
    )
    CHAT_FALLBACK_LLM_BASE_URL: Optional[str] = os.getenv(
        "CHAT_FALLBACK_LLM_BASE_URL", "https://xiaoai.plus/v1"
    )
    CHAT_FALLBACK_LLM_MODEL: Optional[str] = os.getenv(
        "CHAT_FALLBACK_LLM_MODEL", "gemini-2.5-flash-lite"
    )
    CHAT_FALLBACK_EMBEDDING_API_KEY: Optional[str] = os.getenv(
        "CHAT_FALLBACK_EMBEDDING_API_KEY",
        "sk-EbsK7TIUvhjvUkNTNX9gW8RGD0gDHDPTBOknSuy57SkOkOhE",
    )
    CHAT_FALLBACK_EMBEDDING_BASE_URL: Optional[str] = os.getenv(
        "CHAT_FALLBACK_EMBEDDING_BASE_URL", "https://xiaoai.plus/v1"
    )
    CHAT_FALLBACK_EMBEDDING_MODEL: Optional[str] = os.getenv(
        "CHAT_FALLBACK_EMBEDDING_MODEL", "gemini-embedding-001"
    )

    # 任务队列配置
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"  # Celery消息代理URL
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"  # Celery结果后端存储

    # 数据库配置
    MONGO_URI: str = "mongodb://localhost:27017/docsgpt"  # MongoDB连接URI
    MONGO_DB_NAME: str = "docsgpt"  # MongoDB数据库名称

    # 模型文件路径
    LLM_PATH: str = os.path.join(current_dir, "models/docsgpt-7b-f16.gguf")  # 本地LLM模型文件路径

    # 对话配置
    DEFAULT_MAX_HISTORY: int = 150  # 默认最大对话历史长度
    LLM_TOKEN_LIMITS: dict = {  # 各模型的令牌限制
        "gpt-4o-mini": 128000,  # GPT-4o-mini令牌限制
        "gpt-3.5-turbo": 4096,  # GPT-3.5-turbo令牌限制
        "claude-2": 1e5,  # Claude-2令牌限制
        "gemini-2.5-flash": 1e6,  # Gemini-2.5-flash令牌限制
    }

    # 文件处理配置
    UPLOAD_FOLDER: str = "inputs"  # 文件上传目录
    PARSE_PDF_AS_IMAGE: bool = False  # 是否将PDF解析为图像
    PARSE_IMAGE_REMOTE: bool = False  # 是否远程解析图像

    # 向量存储配置
    VECTOR_STORE: str = (
        "faiss"  # 向量存储类型：faiss, elasticsearch, qdrant, milvus, lancedb
    )

    # 检索器和代理配置
    RETRIEVERS_ENABLED: list = ["classic_rag"]  # 启用的检索器列表
    AGENT_NAME: str = "classic"  # 代理名称

    # 备用LLM配置
    FALLBACK_LLM_PROVIDER: Optional[str] = None  # 备用LLM提供商
    FALLBACK_LLM_NAME: Optional[str] = None  # 备用LLM模型名称
    FALLBACK_LLM_API_KEY: Optional[str] = None  # 备用LLM API密钥

    # Google Drive集成配置
    GOOGLE_CLIENT_ID: Optional[str] = None  # Google OAuth客户端ID
    GOOGLE_CLIENT_SECRET: Optional[str] = None  # Google OAuth客户端密钥
    CONNECTOR_REDIRECT_BASE_URI: Optional[str] = "http://127.0.0.1:7091/api/connectors/callback"  # 连接器回调URI
    # 在提供商控制台中追加?provider={provider_name}，如http://127.0.0.1:7091/api/connectors/callback?provider=google_drive

    # LLM缓存配置
    CACHE_REDIS_URL: str = "redis://localhost:6379/2"  # Redis缓存URL

    # API配置
    API_URL: str = "http://localhost:7091"  # 后端API URL，用于Celery工作进程

    # API密钥配置
    API_KEY: Optional[str] = None  # LLM API密钥
    EMBEDDINGS_KEY: Optional[str] = (
        None  # 嵌入模型API密钥（如使用OpenAI，可复制API_KEY）
    )

    # OpenAI/Azure配置
    OPENAI_API_BASE: Optional[str] = None  # Azure OpenAI API基础URL
    OPENAI_API_VERSION: Optional[str] = None  # Azure OpenAI API版本
    AZURE_DEPLOYMENT_NAME: Optional[str] = None  # Azure部署名称（用于问答）
    AZURE_EMBEDDINGS_DEPLOYMENT_NAME: Optional[str] = (
        None  # Azure嵌入模型部署名称
    )
    OPENAI_BASE_URL: Optional[str] = (
        None  # OpenAI兼容模型的基础URL
    )

    # Elasticsearch配置
    ELASTIC_CLOUD_ID: Optional[str] = None  # Elasticsearch云ID
    ELASTIC_USERNAME: Optional[str] = None  # Elasticsearch用户名
    ELASTIC_PASSWORD: Optional[str] = None  # Elasticsearch密码
    ELASTIC_URL: Optional[str] = None  # Elasticsearch URL
    ELASTIC_INDEX: Optional[str] = "docsgpt"  # Elasticsearch索引名称

    # AWS SageMaker配置
    SAGEMAKER_ENDPOINT: Optional[str] = None  # SageMaker端点名称
    SAGEMAKER_REGION: Optional[str] = None  # SageMaker区域名称
    SAGEMAKER_ACCESS_KEY: Optional[str] = None  # SageMaker访问密钥
    SAGEMAKER_SECRET_KEY: Optional[str] = None  # SageMaker秘密密钥

    # PremAI配置
    PREMAI_PROJECT_ID: Optional[str] = None  # PremAI项目ID

    # Qdrant向量存储配置
    QDRANT_COLLECTION_NAME: Optional[str] = "docsgpt"  # Qdrant集合名称
    QDRANT_LOCATION: Optional[str] = None  # Qdrant位置
    QDRANT_URL: Optional[str] = None  # Qdrant URL
    QDRANT_PORT: Optional[int] = 6333  # Qdrant端口
    QDRANT_GRPC_PORT: int = 6334  # Qdrant gRPC端口
    QDRANT_PREFER_GRPC: bool = False  # 是否优先使用gRPC
    QDRANT_HTTPS: Optional[bool] = None  # 是否使用HTTPS
    QDRANT_API_KEY: Optional[str] = None  # Qdrant API密钥
    QDRANT_PREFIX: Optional[str] = None  # Qdrant前缀
    QDRANT_TIMEOUT: Optional[float] = None  # Qdrant超时时间
    QDRANT_HOST: Optional[str] = None  # Qdrant主机
    QDRANT_PATH: Optional[str] = None  # Qdrant路径
    QDRANT_DISTANCE_FUNC: str = "Cosine"  # Qdrant距离函数

    # PGVector向量存储配置
    PGVECTOR_CONNECTION_STRING: Optional[str] = None  # PGVector连接字符串

    # Milvus向量存储配置
    MILVUS_COLLECTION_NAME: Optional[str] = "docsgpt"  # Milvus集合名称
    MILVUS_URI: Optional[str] = "./milvus_local.db"  # Milvus URI（默认使用lite版本）
    MILVUS_TOKEN: Optional[str] = ""  # Milvus访问令牌

    # LanceDB向量存储配置
    LANCEDB_PATH: str = "/tmp/lancedb"  # LanceDB本地数据存储路径
    LANCEDB_TABLE_NAME: Optional[str] = (
        "docsgpts"  # 用于存储向量的表名称
    )

    # Flask应用配置
    FLASK_DEBUG_MODE: bool = False  # Flask调试模式开关
    FLASK_HOST: str = "0.0.0.0"  # Flask监听主机地址
    FLASK_PORT: int = 7091  # Flask服务端口

    # 存储配置
    STORAGE_TYPE: str = "local"  # 存储类型：local或s3
    URL_STRATEGY: str = "backend"  # URL策略：backend或s3

    # JWT配置
    JWT_SECRET_KEY: str = "docsgpt-secret-key-change-in-production"  # JWT签名密钥，生产环境请更换

    # 加密配置
    ENCRYPTION_SECRET_KEY: str = "default-docsgpt-encryption-key"  # 数据加密密钥

    # Internal service credentials (used by background workers)
    INTERNAL_SERVICE_USERNAME: Optional[str] = os.getenv(
        "INTERNAL_SERVICE_USERNAME"
    )
    INTERNAL_SERVICE_PASSWORD: Optional[str] = os.getenv(
        "INTERNAL_SERVICE_PASSWORD"
    )


# 配置实例化
path = Path(__file__).parent.parent.absolute()  # 获取应用根目录路径
settings = Settings(_env_file=path.joinpath(".env"), _env_file_encoding="utf-8")  # 创建配置实例，从.env文件加载
