"""
logging_config.py - 核心功能模块
功能：核心功能模块，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
from logging.config import dictConfig  # 日志记录

def setup_logging():
    dictConfig({
        'version': 1,
        'formatters': {
            'default': {
                'format': '[%(asctime)s] %(levelname)s in %(module)s: %(message)s',
            }
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stdout",
                "formatter": "default",
            },
            "buffer": {
                "class": "application.core.logging_buffer.InMemoryLogHandler",
                "formatter": "default",
            }
        },
        'root': {
            'level': 'INFO',
            'handlers': ['console', 'buffer'],
        },
    })
