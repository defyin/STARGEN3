"""
base.py - 业务逻辑处理
功能：业务逻辑处理，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
from abc import ABC, abstractmethod


class BaseTTS(ABC):
    def __init__(self):
        pass

    @abstractmethod
    def text_to_speech(self, *args, **kwargs):
        pass