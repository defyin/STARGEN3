"""
DocsGPT Flask应用程序主入口文件
功能：初始化Flask应用、配置路由、设置认证和CORS
创建时间：2024年
依赖：Flask、JWT认证、Celery任务队列、MongoDB
"""
import logging
import os  # 操作系统接口，用于环境变量和文件操作
import platform  # 平台检测，用于Windows路径兼容性处理
import uuid  # UUID生成，用于创建唯一标识符

import dotenv  # 环境变量加载器，从.env文件加载配置
from flask import Flask, jsonify, redirect, request  # Flask核心组件
from jose import jwt  # JWT令牌处理库

from application.auth import handle_auth  # 认证处理模块

from application.core.logging_config import setup_logging  # 日志配置模块

setup_logging()  # 初始化日志系统
logger = logging.getLogger(__name__)

# 导入API蓝图模块（延迟导入避免循环依赖）
from application.api import api  # noqa: E402  # API主蓝图
from application.api.answer import answer  # noqa: E402  # 问答API蓝图
from application.api.auth.routes import auth_blueprint  # noqa: E402  # 认证API蓝图
from application.api.internal.routes import internal  # noqa: E402  # 内部API蓝图
from application.api.user.routes import user  # noqa: E402  # 用户API蓝图
from application.api.connector.routes import connector  # noqa: E402  # 连接器API蓝图
from application.api.writing.routes import writing_blueprint  # noqa: E402  # 写作工作区API蓝图
from application.api.ops.routes import ops_blueprint  # noqa: E402  # 运维API蓝图
from application.celery_init import celery  # noqa: E402  # Celery异步任务队列
from application.core.settings import settings  # noqa: E402  # 应用配置设置
from application.security.user_service import (  # noqa: E402
    ensure_default_admin,
    ensure_user_indexes,
)

# Windows平台兼容性处理
if platform.system() == "Windows":  # 检测是否为Windows系统
    import pathlib  # 导入路径处理库
    # 修复Windows下的路径兼容性问题
    pathlib.PosixPath = pathlib.WindowsPath

dotenv.load_dotenv()  # 加载.env环境变量文件

# 创建Flask应用实例
app = Flask(__name__)

# 注册API蓝图模块
app.register_blueprint(auth_blueprint)  # 注册认证相关API路由
app.register_blueprint(user)  # 注册用户相关API路由
app.register_blueprint(answer)  # 注册问答相关API路由
app.register_blueprint(internal)  # 注册内部API路由
app.register_blueprint(connector)  # 注册连接器API路由
app.register_blueprint(writing_blueprint)  # 注册写作工作区API路由
app.register_blueprint(ops_blueprint)  # 注册运维API路由

# 配置Flask应用参数
app.config.update(
    UPLOAD_FOLDER="inputs",  # 文件上传目录
    CELERY_BROKER_URL=settings.CELERY_BROKER_URL,  # Celery消息代理URL
    CELERY_RESULT_BACKEND=settings.CELERY_RESULT_BACKEND,  # Celery结果后端存储
    MONGO_URI=settings.MONGO_URI,  # MongoDB连接URI
)

# 配置Celery异步任务队列
celery.config_from_object("application.celeryconfig")  # 从配置文件加载Celery配置
api.init_app(app)  # 初始化Flask-RESTX API扩展

# JWT密钥配置和初始化
if settings.AUTH_TYPE in ("simple_jwt", "session_jwt", "user_login") and not settings.JWT_SECRET_KEY:  # 如果启用JWT认证但未设置密钥
    key_file = ".jwt_secret_key"  # JWT密钥文件路径
    try:
        # 尝试从文件读取现有密钥
        with open(key_file, "r") as f:  # 打开密钥文件
            settings.JWT_SECRET_KEY = f.read().strip()  # 读取并设置JWT密钥
    except FileNotFoundError:  # 如果密钥文件不存在
        new_key = os.urandom(32).hex()  # 生成新的32字节随机密钥
        with open(key_file, "w") as f:  # 创建新的密钥文件
            f.write(new_key)  # 写入新密钥
        settings.JWT_SECRET_KEY = new_key  # 设置JWT密钥
    except Exception as e:  # 处理其他异常
        raise RuntimeError(f"Failed to setup JWT_SECRET_KEY: {e}")  # 抛出运行时错误

# 简单JWT令牌生成（用于本地开发）
SIMPLE_JWT_TOKEN = None  # 初始化简单JWT令牌变量
if settings.AUTH_TYPE == "simple_jwt":  # 如果使用简单JWT认证模式
    payload = {"sub": "local"}  # 创建本地用户载荷
    SIMPLE_JWT_TOKEN = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS256")  # 生成JWT令牌
    logger.info("Generated Simple JWT token for local usage")

# 用户登录模式下初始化数据库
if settings.AUTH_TYPE == "user_login":
    ensure_user_indexes()
    ensure_default_admin()

AUTH_EXEMPT_PATHS = {
    "/",
    "/api/config",
    "/api/auth/login",
    "/api/auth/logout",
}


@app.route("/")  # 根路由装饰器
def home():
    """
    首页路由处理函数
    功能：根据请求来源重定向到前端或返回欢迎信息
    """
    # 检查是否为本地请求，重定向到前端开发服务器
    if request.remote_addr in ("0.0.0.0", "127.0.0.1", "localhost", "172.18.0.1"):
        return redirect("http://localhost:5173")  # 重定向到Vite开发服务器
    else:
        return "Welcome to STARGEN Backend!"  # 返回后端欢迎信息


@app.route("/api/config")  # 配置信息路由装饰器
def get_config():
    """
    获取应用配置信息的API端点
    功能：返回认证类型和是否需要认证的配置信息
    """
    host_url = request.host_url.rstrip("/")
    configured_api_url = settings.API_URL.rstrip("/") if settings.API_URL else ""
    fallback_hosts = {"http://localhost:7091", "http://127.0.0.1:7091", "http://0.0.0.0:7091"}
    if not configured_api_url or configured_api_url in fallback_hosts:
        configured_api_url = host_url

    response = {
        "auth_type": settings.AUTH_TYPE,  # 当前认证类型
        "requires_auth": settings.AUTH_TYPE
        in ["simple_jwt", "session_jwt", "user_login"],  # 是否需要认证
        "embeddings_name": settings.EMBEDDINGS_NAME,
        "vector_store": settings.VECTOR_STORE,
        "api_url": configured_api_url,
    }
    return jsonify(response)  # 返回JSON格式的配置信息


@app.route("/api/generate_token")  # 令牌生成路由装饰器
def generate_token():
    """
    生成JWT令牌的API端点
    功能：为会话JWT模式生成新的用户令牌
    """
    if settings.AUTH_TYPE == "session_jwt":  # 仅在会话JWT模式下生成令牌
        new_user_id = str(uuid.uuid4())  # 生成新的用户ID
        token = jwt.encode(
            {"sub": new_user_id}, settings.JWT_SECRET_KEY, algorithm="HS256"  # 编码JWT令牌
        )
        return jsonify({"token": token})  # 返回生成的令牌
    return jsonify({"error": "Token generation not allowed in current auth mode"}), 400  # 返回错误信息


@app.before_request  # 请求前置处理装饰器
def authenticate_request():
    """
    请求认证中间件
    功能：在每个请求处理前进行身份认证检查
    """
    if request.method == "OPTIONS":  # 处理CORS预检请求
        return "", 200  # 直接返回200状态码
    decoded_token = handle_auth(request)  # 处理请求认证
    if not decoded_token:  # 如果没有令牌
        request.decoded_token = None  # 设置为None
        if (
            settings.AUTH_TYPE == "user_login"
            and request.path not in AUTH_EXEMPT_PATHS
        ):
            return jsonify({"error": "Unauthorized"}), 401
    elif "error" in decoded_token:  # 如果认证出错
        return jsonify(decoded_token), 401  # 返回401未授权错误
    else:
        request.decoded_token = decoded_token  # 设置解码后的令牌


@app.after_request  # 请求后置处理装饰器
def after_request(response):
    """
    CORS跨域资源共享中间件
    功能：为所有响应添加CORS头部，允许跨域访问
    """
    response.headers.add("Access-Control-Allow-Origin", "*")  # 允许所有域名跨域访问
    response.headers.add("Access-Control-Allow-Headers", "Content-Type, Authorization")  # 允许的请求头
    response.headers.add(
        "Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS"  # 允许的HTTP方法
    )
    return response  # 返回修改后的响应


# 应用程序入口点
if __name__ == "__main__":  # 如果直接运行此文件
    app.run(
        host=settings.FLASK_HOST,
        port=settings.FLASK_PORT,
        debug=settings.FLASK_DEBUG_MODE,
    )  # 启动Flask开发服务器
