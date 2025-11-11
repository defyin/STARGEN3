"""
兼容Flask应用的日志初始化，复用仓库统一的logging_config模块。
"""
from logging_config import configure_logging


def setup_logging() -> None:
    configure_logging()
