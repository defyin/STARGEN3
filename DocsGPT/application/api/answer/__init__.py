"""
__init__.py - API接口定义和路由处理
功能：API接口定义和路由处理，处理相关业务逻辑
创建时间：2024年
依赖：Flask Web框架
"""
from application.api import api
from application.api.answer.routes import answer
from application.api.answer.routes.answer import AnswerResource
from application.api.answer.routes.base import answer_ns
from application.api.answer.routes.stream import StreamResource

api.add_namespace(answer_ns)


def init_answer_routes():
    api.add_resource(StreamResource, "/stream")
    api.add_resource(AnswerResource, "/api/answer")


init_answer_routes()
