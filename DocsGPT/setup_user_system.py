#!/usr/bin/env python3
"""
DocsGPT用户管理系统启动脚本
功能：初始化用户管理系统，创建默认管理员账户，验证系统配置
创建时间：2024年
依赖：MongoDB数据库、用户服务模块
"""

import os
import sys
import logging
from datetime import datetime

# 添加应用路径到Python路径
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from application.core.settings import settings  # 应用配置
from application.core.mongo_db import MongoDB  # MongoDB连接
from application.security.user_service import (  # 用户服务
    ensure_user_indexes,
    ensure_default_admin,
    get_user_by_username,
    create_user,
    list_users,
    UserAlreadyExistsError
)

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def check_mongodb_connection():
    """检查MongoDB连接状态"""
    try:
        client = MongoDB.get_client()  # 获取MongoDB客户端
        client.admin.command('ping')  # 发送ping命令测试连接
        logger.info("✅ MongoDB连接成功")
        return True
    except Exception as e:
        logger.error(f"❌ MongoDB连接失败: {e}")
        return False


def check_system_configuration():
    """检查系统配置"""
    logger.info("🔍 检查系统配置...")
    
    # 检查认证类型
    if settings.AUTH_TYPE != "user_login":
        logger.warning(f"⚠️  AUTH_TYPE当前为: {settings.AUTH_TYPE}")
        logger.warning("   建议设置为 'user_login' 启用完整用户管理")
    else:
        logger.info("✅ AUTH_TYPE已正确设置为 'user_login'")
    
    # 检查JWT密钥
    if not settings.JWT_SECRET_KEY or settings.JWT_SECRET_KEY == "":
        logger.error("❌ JWT_SECRET_KEY未设置，请在settings.py中配置")
        return False
    else:
        logger.info("✅ JWT_SECRET_KEY已配置")
    
    # 检查MongoDB配置
    if not settings.MONGO_URI:
        logger.error("❌ MONGO_URI未设置，请配置MongoDB连接字符串")
        return False
    else:
        logger.info(f"✅ MongoDB URI: {settings.MONGO_URI}")
    
    return True


def initialize_user_system():
    """初始化用户管理系统"""
    logger.info("🚀 初始化用户管理系统...")
    
    try:
        # 创建用户索引
        logger.info("📝 创建用户数据库索引...")
        ensure_user_indexes()
        logger.info("✅ 用户索引创建成功")
        
        # 创建默认管理员账户
        logger.info("👤 创建默认管理员账户...")
        admin_user = ensure_default_admin()
        logger.info(f"✅ 管理员账户已就绪: {admin_user['username']}")
        
        return True
    except Exception as e:
        logger.error(f"❌ 用户系统初始化失败: {e}")
        return False


def create_demo_users():
    """创建演示用户账户（可选）"""
    demo_users = [
        {"username": "user1", "password": "password123", "role": "user"},
        {"username": "user2", "password": "password123", "role": "user"},
    ]
    
    logger.info("👥 创建演示用户账户...")
    for user_data in demo_users:
        try:
            create_user(
                username=user_data["username"],
                password=user_data["password"],
                role=user_data["role"]
            )
            logger.info(f"✅ 创建用户: {user_data['username']}")
        except UserAlreadyExistsError:
            logger.info(f"ℹ️  用户已存在: {user_data['username']}")
        except Exception as e:
            logger.error(f"❌ 创建用户失败 {user_data['username']}: {e}")


def display_user_list():
    """显示当前用户列表"""
    try:
        users = list_users()  # 获取用户列表
        logger.info("📋 当前用户列表:")
        logger.info("-" * 60)
        logger.info(f"{'用户名':<15} {'角色':<10} {'创建时间':<20}")
        logger.info("-" * 60)
        
        for user in users:
            created_at = user.get('created_at', 'N/A')
            if created_at and created_at != 'N/A':
                # 格式化时间显示
                try:
                    if isinstance(created_at, str):
                        created_at = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                    created_at = created_at.strftime('%Y-%m-%d %H:%M')
                except:
                    created_at = str(created_at)[:19]
            
            logger.info(f"{user['username']:<15} {user['role']:<10} {created_at:<20}")
        
        logger.info("-" * 60)
        logger.info(f"总计: {len(users)} 个用户")
        
    except Exception as e:
        logger.error(f"❌ 获取用户列表失败: {e}")


def main():
    """主函数"""
    logger.info("🎯 DocsGPT用户管理系统初始化")
    logger.info("=" * 50)
    
    # 1. 检查系统配置
    if not check_system_configuration():
        logger.error("💥 系统配置检查失败，请修复配置后重试")
        sys.exit(1)
    
    # 2. 检查MongoDB连接
    if not check_mongodb_connection():
        logger.error("💥 数据库连接失败，请检查MongoDB服务")
        sys.exit(1)
    
    # 3. 初始化用户系统
    if not initialize_user_system():
        logger.error("💥 用户系统初始化失败")
        sys.exit(1)
    
    # 4. 创建演示用户（可选）
    create_demo = input("\n❓ 是否创建演示用户账户？(y/N): ").lower().strip()
    if create_demo in ['y', 'yes']:
        create_demo_users()
    
    # 5. 显示用户列表
    display_user_list()
    
    # 6. 显示使用说明
    logger.info("\n🎉 用户管理系统初始化完成！")
    logger.info("=" * 50)
    logger.info("📖 使用说明:")
    logger.info("1. 默认管理员账户: admin / admin")
    logger.info("2. 访问 http://localhost:7091/login 进行登录")
    logger.info("3. 管理员可在设置页面管理用户")
    logger.info("4. 普通用户只能使用AI对话功能")
    logger.info("=" * 50)


if __name__ == "__main__":
    main()
