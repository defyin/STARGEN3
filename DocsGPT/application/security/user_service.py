"""
user_service.py - 用户安全相关工具
功能：提供与用户账户、角色和密码管理相关的辅助函数
创建时间：2025年
依赖：MongoDB数据库、Werkzeug密码哈希工具
"""
from __future__ import annotations

import datetime
import uuid
from typing import Dict, List, Optional

from werkzeug.security import check_password_hash, generate_password_hash

from application.core.mongo_db import MongoDB
from application.core.settings import settings
from pymongo import ReturnDocument

USERS_COLLECTION = "users"


class UserAlreadyExistsError(Exception):
    """在尝试创建重复用户时抛出的异常"""


class UserNotFoundError(Exception):
    """在查找不到用户时抛出的异常"""


def _get_users_collection():
    client = MongoDB.get_client()
    db = client[settings.MONGO_DB_NAME]
    return db[USERS_COLLECTION]


def ensure_user_indexes() -> None:
    """确保用户集合上存在所需索引"""
    collection = _get_users_collection()
    collection.create_index("user_id", unique=True, background=True)
    collection.create_index("username", unique=True, background=True)


def _default_preferences() -> Dict:
    return {
        "pinned": [],
        "shared_with_me": [],
    }


def _now() -> datetime.datetime:
    return datetime.datetime.utcnow()


def ensure_default_admin() -> Dict:
    """确保默认管理员账户存在"""
    collection = _get_users_collection()

    admin = collection.find_one({"username": "admin"})
    if admin:
        return admin

    admin_doc = {
        "user_id": str(uuid.uuid4()),
        "username": "admin",
        "password_hash": generate_password_hash("admin"),
        "role": "admin",
        "agent_preferences": _default_preferences(),
        "created_at": _now(),
        "updated_at": _now(),
    }

    collection.insert_one(admin_doc)
    return admin_doc


def create_user(username: str, password: str, role: str = "user") -> Dict:
    collection = _get_users_collection()
    existing = collection.find_one({"username": username})
    if existing:
        raise UserAlreadyExistsError("Username already exists")

    user_doc = {
        "user_id": str(uuid.uuid4()),
        "username": username,
        "password_hash": generate_password_hash(password),
        "role": role,
        "agent_preferences": _default_preferences(),
        "created_at": _now(),
        "updated_at": _now(),
    }
    collection.insert_one(user_doc)
    return user_doc


def list_users() -> List[Dict]:
    collection = _get_users_collection()
    docs = collection.find({}, {"password_hash": 0})
    return [serialize_user(doc) for doc in docs]


def get_user_by_username(username: str) -> Optional[Dict]:
    collection = _get_users_collection()
    return collection.find_one({"username": username})


def get_user_by_id(user_id: str) -> Optional[Dict]:
    collection = _get_users_collection()
    return collection.find_one({"user_id": user_id})


def verify_password(stored_hash: str, password: str) -> bool:
    return check_password_hash(stored_hash, password)


def _to_iso(value: Optional[datetime.datetime]) -> Optional[str]:
    if not value:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return value.isoformat()


def serialize_user(user_doc: Dict) -> Dict:
    return {
        "user_id": user_doc.get("user_id"),
        "username": user_doc.get("username"),
        "role": user_doc.get("role", "user"),
        "created_at": _to_iso(user_doc.get("created_at")),
        "updated_at": _to_iso(user_doc.get("updated_at")),
    }


def update_user(
    user_id: str,
    *,
    password: Optional[str] = None,
    role: Optional[str] = None,
) -> Dict:
    collection = _get_users_collection()
    updates: Dict = {"updated_at": _now()}
    if password:
        updates["password_hash"] = generate_password_hash(password)
    if role:
        updates["role"] = role

    updated = collection.find_one_and_update(
        {"user_id": user_id},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise UserNotFoundError("User not found")
    return serialize_user(updated)


def delete_user(user_id: str) -> None:
    collection = _get_users_collection()
    result = collection.delete_one({"user_id": user_id})
    if result.deleted_count == 0:
        raise UserNotFoundError("User not found")


def is_last_admin(user_id: str) -> bool:
    collection = _get_users_collection()
    admin_count = collection.count_documents({"role": "admin"})
    if admin_count > 1:
        return False
    doc = collection.find_one({"user_id": user_id})
    if not doc:
        raise UserNotFoundError("User not found")
    return doc.get("role") == "admin"
