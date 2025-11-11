#!/usr/bin/env python3
"""
STARGEN应用启动器
功能：正确设置Python路径并启动Flask应用
"""

import logging
import os
import sys

# 获取项目根目录
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# 将项目根目录添加到Python路径的最前面
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# 设置PYTHONPATH环境变量
os.environ['PYTHONPATH'] = PROJECT_ROOT

# 加载环境变量
import dotenv
dotenv.load_dotenv(os.path.join(PROJECT_ROOT, '.env'))

# 设置默认环境变量
os.environ.setdefault('AUTH_TYPE', 'user_login')
os.environ.setdefault('JWT_SECRET_KEY', 'stargen-secret-key-change-in-production')
os.environ.setdefault('MONGO_URI', 'mongodb://localhost:27017/stargen')

try:
    from logging_config import get_logger
except ImportError:  # pragma: no cover - fallback
    def get_logger(name=None):
        logging.basicConfig(level=logging.INFO)
        return logging.getLogger(name)


logger = get_logger(__name__)

logger.info("🚀 启动STARGEN...")
logger.info("📍 项目根目录: %s", PROJECT_ROOT)
logger.info("🔧 Python路径: %s", sys.path[:3])

# 导入并启动应用
try:
    from application.app import app
    
    logger.info("✅ 应用模块加载成功")
    logger.info("🌐 启动Flask服务器...")
    logger.info("   - 后端地址: http://localhost:7091")
    logger.info("   - 前端地址: http://localhost:5175")
    logger.info("   - 登录页面: http://localhost:5175/login")
    
    app.run(
        host='0.0.0.0',
        port=7091,
        debug=True,
        use_reloader=False
    )
    
except Exception as e:
    logger.error("❌ 启动失败: %s", e, exc_info=True)
    import traceback
    traceback.print_exc()
    sys.exit(1)
