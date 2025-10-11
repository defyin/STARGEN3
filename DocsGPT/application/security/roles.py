"""
roles.py - 权限控制辅助工具
功能：提供基于角色的访问控制装饰器
创建时间：2025年
依赖：Flask Web框架
"""
from functools import wraps
from typing import Iterable

from flask import jsonify, make_response, request


def require_roles(allowed_roles: Iterable[str]):
    """基于角色的访问控制装饰器"""

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            decoded_token = getattr(request, "decoded_token", None)
            if not decoded_token:
                return make_response(jsonify({"success": False, "message": "Unauthorized"}), 401)

            role = decoded_token.get("role")
            if role not in allowed_roles:
                return make_response(jsonify({"success": False, "message": "Forbidden"}), 403)
            return func(*args, **kwargs)

        return wrapper

    return decorator


def require_admin(func):
    """快捷装饰器：仅允许管理员访问"""

    return require_roles(["admin"])(func)

