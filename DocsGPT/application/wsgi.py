"""
wsgi.py - 业务逻辑处理
功能：业务逻辑处理，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
from application.app import app
from application.core.settings import settings

if __name__ == "__main__":
    app.run(
        host=settings.FLASK_HOST,
        port=settings.FLASK_PORT,
        debug=settings.FLASK_DEBUG_MODE,
    )
