"""
mongo_db.py - 核心功能模块
功能：核心功能模块，处理相关业务逻辑
创建时间：2024年
依赖：MongoDB数据库
"""
from application.core.settings import settings
from pymongo import MongoClient  # MongoDB驱动


class MongoDB:
    _client = None

    @classmethod
    def get_client(cls):
        """
        Get the MongoDB client instance, creating it if necessary.
        """
        if cls._client is None:
            cls._client = MongoClient(settings.MONGO_URI)
        return cls._client

    @classmethod
    def close_client(cls):
        """
        Close the MongoDB client connection.
        """
        if cls._client is not None:
            cls._client.close()
            cls._client = None
