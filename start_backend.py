#!/usr/bin/env python3
"""
DocsGPT后端启动脚本
功能：正确设置Python路径并启动Flask应用
创建时间：2024年
"""

import os
import sys
import logging

# 设置项目根目录
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PROJECT_ROOT)

# 设置环境变量
os.environ['PYTHONPATH'] = PROJECT_ROOT

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('backend.log'),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)

def check_dependencies():
    """检查必要的依赖"""
    try:
        import flask
        import pymongo
        import dotenv
        import jose
        logger.info("✅ 所有必要依赖已安装")
        return True
    except ImportError as e:
        logger.error(f"❌ 缺少依赖: {e}")
        return False

def setup_environment():
    """设置环境变量"""
    # 加载.env文件
    env_path = os.path.join(PROJECT_ROOT, '.env')
    if os.path.exists(env_path):
        import dotenv
        dotenv.load_dotenv(env_path)
        logger.info("✅ 已加载.env配置文件")
    
    # 设置默认环境变量
    defaults = {
        'FLASK_ENV': 'development',
        'FLASK_DEBUG': 'True',
        'AUTH_TYPE': 'user_login',
        'JWT_SECRET_KEY': 'docsgpt-secret-key-change-in-production',
        'MONGO_URI': 'mongodb://localhost:27017/docsgpt',
        'LLM_PROVIDER': 'docsgpt',
        'API_KEY': 'docsgpt-api-key',
        'EMBEDDINGS_KEY': 'docsgpt-api-key'
    }
    
    for key, value in defaults.items():
        if not os.environ.get(key):
            os.environ[key] = value
            logger.info(f"设置默认环境变量: {key}")

def start_app():
    """启动Flask应用"""
    try:
        # 导入应用
        from application.app import app
        
        logger.info("🚀 启动DocsGPT后端服务...")
        logger.info(f"📍 项目根目录: {PROJECT_ROOT}")
        logger.info(f"🔧 Python路径: {sys.path[0]}")
        logger.info(f"🌐 访问地址: http://localhost:7091")
        
        # 启动应用
        app.run(
            host='0.0.0.0',
            port=7091,
            debug=True,
            use_reloader=False  # 避免重复启动
        )
        
    except Exception as e:
        logger.error(f"❌ 启动失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def main():
    """主函数"""
    logger.info("🎯 DocsGPT后端启动器")
    logger.info("=" * 50)
    
    # 检查依赖
    if not check_dependencies():
        logger.error("请安装必要的依赖包")
        sys.exit(1)
    
    # 设置环境
    setup_environment()
    
    # 启动应用
    start_app()

if __name__ == "__main__":
    main()
