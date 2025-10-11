#!/usr/bin/env python3
"""
DocsGPT用户管理系统测试脚本
功能：全面测试用户管理系统的各项功能，包括认证、权限控制等
创建时间：2024年
依赖：requests库、用户服务模块
"""

import os
import sys
import json
import requests
import logging
from datetime import datetime

# 添加应用路径到Python路径
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from application.core.settings import settings  # 应用配置
from application.security.user_service import (  # 用户服务
    get_user_by_username,
    verify_password,
    create_user,
    UserAlreadyExistsError
)

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 测试配置
BASE_URL = "http://localhost:7091"  # API基础URL
TEST_ADMIN = {"username": "admin", "password": "admin"}  # 测试管理员账户
TEST_USER = {"username": "testuser", "password": "testpass123"}  # 测试普通用户


class UserSystemTester:
    """用户系统测试类"""
    
    def __init__(self):
        self.admin_token = None  # 管理员令牌
        self.user_token = None   # 普通用户令牌
        self.session = requests.Session()  # HTTP会话
        self.session.headers.update({'Content-Type': 'application/json'})  # 设置请求头
    
    def test_database_functions(self):
        """测试数据库层面的用户功能"""
        logger.info("🔍 测试数据库用户功能...")
        
        try:
            # 测试获取管理员用户
            admin_user = get_user_by_username("admin")
            if admin_user:
                logger.info("✅ 管理员用户存在于数据库")
                
                # 测试密码验证
                if verify_password(admin_user['password_hash'], "admin"):
                    logger.info("✅ 管理员密码验证成功")
                else:
                    logger.error("❌ 管理员密码验证失败")
                    return False
            else:
                logger.error("❌ 管理员用户不存在")
                return False
            
            # 测试创建测试用户
            try:
                create_user(TEST_USER["username"], TEST_USER["password"], "user")
                logger.info(f"✅ 创建测试用户: {TEST_USER['username']}")
            except UserAlreadyExistsError:
                logger.info(f"ℹ️  测试用户已存在: {TEST_USER['username']}")
            
            return True
            
        except Exception as e:
            logger.error(f"❌ 数据库功能测试失败: {e}")
            return False
    
    def test_login_api(self, username, password):
        """测试登录API"""
        logger.info(f"🔐 测试登录API: {username}")
        
        try:
            response = self.session.post(
                f"{BASE_URL}/api/auth/login",
                json={"username": username, "password": password}
            )
            
            if response.status_code == 200:
                data = response.json()
                token = data.get('token')
                user_info = data.get('user')
                
                logger.info(f"✅ 登录成功: {username}")
                logger.info(f"   角色: {user_info.get('role')}")
                logger.info(f"   用户ID: {user_info.get('user_id')}")
                
                return token
            else:
                logger.error(f"❌ 登录失败: {response.status_code} - {response.text}")
                return None
                
        except Exception as e:
            logger.error(f"❌ 登录API测试失败: {e}")
            return None
    
    def test_protected_endpoint(self, token, endpoint, expected_status=200):
        """测试受保护的API端点"""
        logger.info(f"🛡️  测试受保护端点: {endpoint}")
        
        try:
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            response = self.session.get(f"{BASE_URL}{endpoint}", headers=headers)
            
            if response.status_code == expected_status:
                logger.info(f"✅ 端点访问成功: {endpoint} (状态码: {response.status_code})")
                return True
            else:
                logger.warning(f"⚠️  端点访问状态: {endpoint} (状态码: {response.status_code})")
                return False
                
        except Exception as e:
            logger.error(f"❌ 端点测试失败 {endpoint}: {e}")
            return False
    
    def test_user_management_api(self, admin_token):
        """测试用户管理API"""
        logger.info("👥 测试用户管理API...")
        
        try:
            # 测试获取用户列表
            headers = {"Authorization": f"Bearer {admin_token}"}
            response = self.session.get(f"{BASE_URL}/api/auth/users", headers=headers)
            
            if response.status_code == 200:
                users = response.json().get('users', [])
                logger.info(f"✅ 获取用户列表成功，共 {len(users)} 个用户")
                
                # 显示用户信息
                for user in users:
                    logger.info(f"   - {user['username']} ({user['role']})")
                
                return True
            else:
                logger.error(f"❌ 获取用户列表失败: {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"❌ 用户管理API测试失败: {e}")
            return False
    
    def test_permission_control(self):
        """测试权限控制"""
        logger.info("🔒 测试权限控制...")
        
        # 管理员权限测试
        admin_endpoints = [
            "/api/auth/users",      # 用户管理
            "/api/user/docs",       # 文档管理
            "/api/user/config",     # 系统配置
        ]
        
        logger.info("👑 测试管理员权限...")
        admin_success = 0
        for endpoint in admin_endpoints:
            if self.test_protected_endpoint(self.admin_token, endpoint):
                admin_success += 1
        
        logger.info(f"   管理员权限测试: {admin_success}/{len(admin_endpoints)} 通过")
        
        # 普通用户权限测试（应该被拒绝访问管理功能）
        logger.info("👤 测试普通用户权限限制...")
        user_denied = 0
        for endpoint in admin_endpoints:
            if self.test_protected_endpoint(self.user_token, endpoint, expected_status=403):
                user_denied += 1
        
        logger.info(f"   普通用户权限限制: {user_denied}/{len(admin_endpoints)} 正确拒绝")
        
        return admin_success > 0 and user_denied > 0
    
    def run_all_tests(self):
        """运行所有测试"""
        logger.info("🧪 开始用户管理系统全面测试")
        logger.info("=" * 60)
        
        test_results = []
        
        # 1. 测试数据库功能
        test_results.append(("数据库功能", self.test_database_functions()))
        
        # 2. 测试管理员登录
        self.admin_token = self.test_login_api(TEST_ADMIN["username"], TEST_ADMIN["password"])
        test_results.append(("管理员登录", self.admin_token is not None))
        
        # 3. 测试普通用户登录
        self.user_token = self.test_login_api(TEST_USER["username"], TEST_USER["password"])
        test_results.append(("普通用户登录", self.user_token is not None))
        
        # 4. 测试用户管理API
        if self.admin_token:
            test_results.append(("用户管理API", self.test_user_management_api(self.admin_token)))
        
        # 5. 测试权限控制
        if self.admin_token and self.user_token:
            test_results.append(("权限控制", self.test_permission_control()))
        
        # 显示测试结果
        logger.info("\n📊 测试结果汇总")
        logger.info("=" * 60)
        
        passed = 0
        total = len(test_results)
        
        for test_name, result in test_results:
            status = "✅ 通过" if result else "❌ 失败"
            logger.info(f"{test_name:<20} {status}")
            if result:
                passed += 1
        
        logger.info("=" * 60)
        logger.info(f"总计: {passed}/{total} 项测试通过")
        
        if passed == total:
            logger.info("🎉 所有测试通过！用户管理系统运行正常")
            return True
        else:
            logger.warning("⚠️  部分测试失败，请检查系统配置")
            return False


def main():
    """主函数"""
    logger.info("🎯 DocsGPT用户管理系统测试")
    logger.info("=" * 50)
    
    # 检查服务器是否运行
    try:
        response = requests.get(f"{BASE_URL}/api/health", timeout=5)
        logger.info("✅ DocsGPT服务器正在运行")
    except:
        logger.error("❌ DocsGPT服务器未运行，请先启动服务器")
        logger.info("   启动命令: python application/app.py")
        sys.exit(1)
    
    # 运行测试
    tester = UserSystemTester()
    success = tester.run_all_tests()
    
    if success:
        logger.info("\n🎊 测试完成！系统已准备就绪")
        logger.info("📖 下一步:")
        logger.info("1. 访问 http://localhost:7091/login")
        logger.info("2. 使用 admin/admin 登录管理员账户")
        logger.info("3. 在设置页面管理用户")
    else:
        logger.error("\n💥 测试失败，请检查系统配置")
        sys.exit(1)


if __name__ == "__main__":
    main()
