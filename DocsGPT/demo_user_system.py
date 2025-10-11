#!/usr/bin/env python3
"""
DocsGPT用户管理系统演示脚本
功能：使用内存数据库演示用户管理系统功能，无需MongoDB
创建时间：2024年
依赖：Flask、JWT、内存存储
"""

import os
import sys
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from werkzeug.security import generate_password_hash, check_password_hash
from jose import jwt
import uuid

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 内存用户数据库
USERS_DB = {}
JWT_SECRET_KEY = "docsgpt-demo-secret-key"
JWT_ALGORITHM = "HS256"


class InMemoryUserService:
    """内存用户服务类"""
    
    @staticmethod
    def create_user(username: str, password: str, role: str = "user") -> Dict:
        """创建用户"""
        if username in USERS_DB:
            raise ValueError("用户已存在")
        
        user_id = str(uuid.uuid4())
        user_doc = {
            "user_id": user_id,
            "username": username,
            "password_hash": generate_password_hash(password),
            "role": role,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        }
        
        USERS_DB[username] = user_doc
        logger.info(f"✅ 创建用户: {username} ({role})")
        return user_doc
    
    @staticmethod
    def get_user_by_username(username: str) -> Optional[Dict]:
        """根据用户名获取用户"""
        return USERS_DB.get(username)
    
    @staticmethod
    def verify_password(stored_hash: str, password: str) -> bool:
        """验证密码"""
        return check_password_hash(stored_hash, password)
    
    @staticmethod
    def list_users() -> List[Dict]:
        """获取用户列表"""
        users = []
        for user_doc in USERS_DB.values():
            user_copy = user_doc.copy()
            user_copy.pop('password_hash', None)  # 移除密码哈希
            users.append(user_copy)
        return users
    
    @staticmethod
    def authenticate_user(username: str, password: str) -> Optional[Dict]:
        """认证用户"""
        user = InMemoryUserService.get_user_by_username(username)
        if not user:
            return None
        
        if not InMemoryUserService.verify_password(user['password_hash'], password):
            return None
        
        return user
    
    @staticmethod
    def create_access_token(user_doc: Dict) -> str:
        """创建访问令牌"""
        expire = datetime.utcnow() + timedelta(minutes=60)
        payload = {
            "sub": user_doc.get("user_id"),
            "username": user_doc.get("username"),
            "role": user_doc.get("role", "user"),
            "exp": expire,
        }
        token = jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
        return token
    
    @staticmethod
    def verify_token(token: str) -> Optional[Dict]:
        """验证令牌"""
        try:
            payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
            return payload
        except jwt.ExpiredSignatureError:
            logger.error("令牌已过期")
            return None
        except jwt.JWTError as e:
            logger.error(f"令牌验证失败: {e}")
            return None


def initialize_demo_data():
    """初始化演示数据"""
    logger.info("🚀 初始化演示用户数据...")
    
    # 创建默认管理员
    try:
        InMemoryUserService.create_user("admin", "admin", "admin")
    except ValueError:
        logger.info("ℹ️  管理员用户已存在")
    
    # 创建演示用户
    demo_users = [
        {"username": "alice", "password": "password123", "role": "user"},
        {"username": "bob", "password": "password123", "role": "user"},
        {"username": "charlie", "password": "password123", "role": "admin"},
    ]
    
    for user_data in demo_users:
        try:
            InMemoryUserService.create_user(
                user_data["username"],
                user_data["password"],
                user_data["role"]
            )
        except ValueError:
            logger.info(f"ℹ️  用户已存在: {user_data['username']}")


def demo_authentication():
    """演示认证功能"""
    logger.info("\n🔐 演示用户认证功能")
    logger.info("-" * 40)
    
    # 测试管理员登录
    admin_user = InMemoryUserService.authenticate_user("admin", "admin")
    if admin_user:
        admin_token = InMemoryUserService.create_access_token(admin_user)
        logger.info("✅ 管理员登录成功")
        logger.info(f"   令牌: {admin_token[:50]}...")
        
        # 验证令牌
        payload = InMemoryUserService.verify_token(admin_token)
        if payload:
            logger.info(f"✅ 令牌验证成功: {payload['username']} ({payload['role']})")
        else:
            logger.error("❌ 令牌验证失败")
    else:
        logger.error("❌ 管理员登录失败")
    
    # 测试普通用户登录
    user = InMemoryUserService.authenticate_user("alice", "password123")
    if user:
        user_token = InMemoryUserService.create_access_token(user)
        logger.info("✅ 普通用户登录成功")
        logger.info(f"   令牌: {user_token[:50]}...")
    else:
        logger.error("❌ 普通用户登录失败")
    
    # 测试错误密码
    failed_user = InMemoryUserService.authenticate_user("admin", "wrongpassword")
    if not failed_user:
        logger.info("✅ 错误密码正确被拒绝")
    else:
        logger.error("❌ 错误密码未被拒绝")


def demo_user_management():
    """演示用户管理功能"""
    logger.info("\n👥 演示用户管理功能")
    logger.info("-" * 40)
    
    # 获取用户列表
    users = InMemoryUserService.list_users()
    logger.info(f"📋 当前用户列表 (共 {len(users)} 个用户):")
    
    logger.info(f"{'用户名':<12} {'角色':<8} {'创建时间':<20}")
    logger.info("-" * 40)
    
    for user in users:
        created_at = user['created_at'].strftime('%Y-%m-%d %H:%M:%S')
        logger.info(f"{user['username']:<12} {user['role']:<8} {created_at}")


def demo_permission_control():
    """演示权限控制"""
    logger.info("\n🔒 演示权限控制功能")
    logger.info("-" * 40)
    
    # 模拟受保护的端点
    protected_endpoints = [
        {"path": "/api/auth/users", "required_role": "admin", "description": "用户管理"},
        {"path": "/api/user/config", "required_role": "admin", "description": "系统配置"},
        {"path": "/api/chat", "required_role": "user", "description": "AI对话"},
    ]
    
    # 测试不同用户的访问权限
    test_users = [
        {"username": "admin", "password": "admin"},
        {"username": "alice", "password": "password123"},
    ]
    
    for test_user in test_users:
        logger.info(f"\n👤 测试用户: {test_user['username']}")
        
        # 认证用户
        user = InMemoryUserService.authenticate_user(test_user['username'], test_user['password'])
        if not user:
            logger.error(f"❌ 用户认证失败: {test_user['username']}")
            continue
        
        user_role = user['role']
        logger.info(f"   角色: {user_role}")
        
        # 测试端点访问权限
        for endpoint in protected_endpoints:
            required_role = endpoint['required_role']
            can_access = (
                user_role == "admin" or  # 管理员可以访问所有
                (user_role == "user" and required_role == "user")  # 普通用户只能访问user端点
            )
            
            status = "✅ 允许" if can_access else "❌ 拒绝"
            logger.info(f"   {endpoint['path']:<20} {status} ({endpoint['description']})")


def demo_jwt_features():
    """演示JWT功能"""
    logger.info("\n🎫 演示JWT令牌功能")
    logger.info("-" * 40)
    
    # 创建令牌
    admin_user = InMemoryUserService.get_user_by_username("admin")
    if admin_user:
        token = InMemoryUserService.create_access_token(admin_user)
        logger.info(f"🔑 生成的JWT令牌:")
        logger.info(f"   {token}")
        
        # 解析令牌
        payload = InMemoryUserService.verify_token(token)
        if payload:
            logger.info(f"\n📋 令牌内容:")
            logger.info(f"   用户ID: {payload.get('sub')}")
            logger.info(f"   用户名: {payload.get('username')}")
            logger.info(f"   角色: {payload.get('role')}")
            logger.info(f"   过期时间: {datetime.fromtimestamp(payload.get('exp'))}")
        
        # 测试过期令牌（模拟）
        logger.info(f"\n⏰ 令牌有效期: 60分钟")
        logger.info(f"   当前时间: {datetime.utcnow()}")
        logger.info(f"   过期时间: {datetime.utcnow() + timedelta(minutes=60)}")


def main():
    """主函数"""
    logger.info("🎯 DocsGPT用户管理系统功能演示")
    logger.info("=" * 60)
    logger.info("📝 注意: 这是一个演示版本，使用内存数据库")
    logger.info("   实际部署时需要配置MongoDB数据库")
    logger.info("=" * 60)
    
    # 初始化演示数据
    initialize_demo_data()
    
    # 演示各项功能
    demo_user_management()
    demo_authentication()
    demo_permission_control()
    demo_jwt_features()
    
    # 总结
    logger.info("\n🎉 功能演示完成！")
    logger.info("=" * 60)
    logger.info("📖 DocsGPT用户管理系统功能:")
    logger.info("✅ 用户认证 (JWT)")
    logger.info("✅ 权限控制 (admin/user)")
    logger.info("✅ 用户管理 (CRUD)")
    logger.info("✅ 密码安全 (哈希存储)")
    logger.info("✅ 令牌管理 (过期控制)")
    logger.info("=" * 60)
    logger.info("🚀 要启用完整系统:")
    logger.info("1. 安装并启动MongoDB")
    logger.info("2. 运行 python setup_user_system.py")
    logger.info("3. 启动DocsGPT应用")
    logger.info("4. 访问 http://localhost:3000/login")


if __name__ == "__main__":
    main()
