"""
base.py - 智能代理实现
功能：智能代理实现，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
from abc import ABC, abstractmethod


class Tool(ABC):
    @abstractmethod
    def execute_action(self, action_name: str, **kwargs):
        pass

    @abstractmethod
    def get_actions_metadata(self):
        """
        Returns a list of JSON objects describing the actions supported by the tool.
        """
        pass

    @abstractmethod
    def get_config_requirements(self):
        """
        Returns a dictionary describing the configuration requirements for the tool.
        """
        pass
