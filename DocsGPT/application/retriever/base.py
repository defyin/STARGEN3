"""
base.py - 信息检索功能
功能：信息检索功能，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
from abc import ABC, abstractmethod


class BaseRetriever(ABC):
    def __init__(self):
        pass

    @abstractmethod
    def search(self, *args, **kwargs):
        pass

    @abstractmethod
    def get_params(self):
        pass
