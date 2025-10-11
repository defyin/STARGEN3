"""
__init__.py - API接口定义和路由处理
功能：API接口定义和路由处理，处理相关业务逻辑
创建时间：2024年
依赖：Flask Web框架
"""
from flask_restx import Api

api = Api(
    version="1.0",
    title="STARGEN API",
    description="API for STARGEN",
)
