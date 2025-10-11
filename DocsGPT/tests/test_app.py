"""
test_app.py - 业务逻辑处理
功能：业务逻辑处理，处理相关业务逻辑
创建时间：2024年
依赖：Flask Web框架
"""
from flask import Flask  # Flask Web框架

try:
    from application.api.answer.routes import answer  # 兼容旧路径
except (ImportError, AttributeError):
    from application.api.answer import answer  # noqa: F401

from application.api.internal.routes import internal
from application.api.user.routes import user
from application.core.settings import settings

answer_blueprint = answer if hasattr(answer, "register") else getattr(
    __import__("application.api.answer", fromlist=["answer"]), "answer"
)



def test_app_config():
    app = Flask(__name__)
    app.register_blueprint(user)
    app.register_blueprint(answer_blueprint)
    app.register_blueprint(internal)
    app.config["UPLOAD_FOLDER"] = "inputs"
    app.config["CELERY_BROKER_URL"] = settings.CELERY_BROKER_URL
    app.config["CELERY_RESULT_BACKEND"] = settings.CELERY_RESULT_BACKEND
    app.config["MONGO_URI"] = settings.MONGO_URI

    assert app.config["UPLOAD_FOLDER"] == "inputs"
    assert app.config["CELERY_BROKER_URL"] == settings.CELERY_BROKER_URL
    assert app.config["CELERY_RESULT_BACKEND"] == settings.CELERY_RESULT_BACKEND
    assert app.config["MONGO_URI"] == settings.MONGO_URI
