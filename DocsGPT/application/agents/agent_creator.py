"""
agent_creator.py - 智能代理实现
功能：智能代理实现，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
from application.agents.classic_agent import ClassicAgent
from application.agents.react_agent import ReActAgent


class AgentCreator:
    agents = {
        "classic": ClassicAgent,
        "react": ReActAgent,
    }

    @classmethod
    def create_agent(cls, type, *args, **kwargs):
        agent_class = cls.agents.get(type.lower())
        if not agent_class:
            raise ValueError(f"No agent class found for type {type}")
        return agent_class(*args, **kwargs)
