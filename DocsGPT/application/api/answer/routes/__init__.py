"""
__init__.py - 答案API蓝图导出
功能：暴露Flask蓝图供外部注册，保持向后兼容
创建时间：2024年
依赖：Flask Web框架
"""
from flask import Blueprint


answer = Blueprint("answer", __name__)

__all__ = ["answer"]
