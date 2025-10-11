"""
SQLite数据库适配器
功能：为DocsGPT提供轻量级数据库支持，替代MongoDB用于开发和测试
创建时间：2024年
依赖：sqlite3标准库
"""

import sqlite3
import json
import uuid
import os
from datetime import datetime
from typing import Dict, List, Optional, Any
import logging

logger = logging.getLogger(__name__)

class SQLiteDB:
    """SQLite数据库管理类"""
    
    def __init__(self, db_path: str = "docsgpt.db"):
        """初始化数据库连接"""
        self.db_path = db_path  # 数据库文件路径
        self.init_database()  # 初始化数据库表结构
    
    def get_connection(self):
        """获取数据库连接"""
        conn = sqlite3.connect(self.db_path)  # 创建数据库连接
        conn.row_factory = sqlite3.Row  # 设置行工厂，返回字典格式结果
        return conn
    
    def init_database(self):
        """初始化数据库表结构"""
        with self.get_connection() as conn:
            # 创建用户表
            conn.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT UNIQUE NOT NULL,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT DEFAULT 'user',
                    agent_preferences TEXT DEFAULT '{}',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # 创建对话表
            conn.execute('''
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT UNIQUE NOT NULL,
                    user_id TEXT,
                    name TEXT,
                    messages TEXT DEFAULT '[]',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # 创建文档源表
            conn.execute('''
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id TEXT UNIQUE NOT NULL,
                    user_id TEXT,
                    name TEXT NOT NULL,
                    type TEXT DEFAULT 'file',
                    location TEXT,
                    status TEXT DEFAULT 'active',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            conn.commit()  # 提交事务
            logger.info("✅ SQLite数据库表结构初始化完成")


class SQLiteUserCollection:
    """用户集合操作类，模拟MongoDB的用户集合"""
    
    def __init__(self, db: SQLiteDB):
        self.db = db  # 数据库实例
    
    def find_one(self, query: Dict) -> Optional[Dict]:
        """查找单个用户"""
        with self.db.get_connection() as conn:
            if 'username' in query:
                cursor = conn.execute(
                    'SELECT * FROM users WHERE username = ?',
                    (query['username'],)
                )
            elif 'user_id' in query:
                cursor = conn.execute(
                    'SELECT * FROM users WHERE user_id = ?',
                    (query['user_id'],)
                )
            else:
                return None
            
            row = cursor.fetchone()  # 获取查询结果
            if row:
                return dict(row)  # 转换为字典格式
            return None
    
    def find(self, query: Dict = None, projection: Dict = None) -> List[Dict]:
        """查找多个用户"""
        with self.db.get_connection() as conn:
            if query is None:
                cursor = conn.execute('SELECT * FROM users')
            else:
                # 简化查询，实际使用中可以扩展
                cursor = conn.execute('SELECT * FROM users')
            
            rows = cursor.fetchall()  # 获取所有结果
            users = [dict(row) for row in rows]  # 转换为字典列表
            
            # 处理投影（排除字段）
            if projection:
                for user in users:
                    for field, exclude in projection.items():
                        if exclude == 0 and field in user:
                            del user[field]
            
            return users
    
    def insert_one(self, document: Dict) -> Dict:
        """插入单个用户"""
        with self.db.get_connection() as conn:
            conn.execute('''
                INSERT INTO users (user_id, username, password_hash, role, agent_preferences)
                VALUES (?, ?, ?, ?, ?)
            ''', (
                document['user_id'],
                document['username'],
                document['password_hash'],
                document.get('role', 'user'),
                json.dumps(document.get('agent_preferences', {}))
            ))
            conn.commit()  # 提交事务
            return document
    
    def find_one_and_update(self, query: Dict, update: Dict, **kwargs) -> Optional[Dict]:
        """查找并更新用户"""
        with self.db.get_connection() as conn:
            # 构建更新语句
            set_clause = update.get('$set', {})
            if not set_clause:
                return None
            
            # 更新用户
            if 'user_id' in query:
                fields = []
                values = []
                for field, value in set_clause.items():
                    fields.append(f"{field} = ?")
                    values.append(value)
                
                values.append(query['user_id'])
                
                conn.execute(
                    f"UPDATE users SET {', '.join(fields)} WHERE user_id = ?",
                    values
                )
                conn.commit()
                
                # 返回更新后的文档
                return self.find_one(query)
            
            return None
    
    def delete_one(self, query: Dict) -> Dict:
        """删除单个用户"""
        with self.db.get_connection() as conn:
            if 'user_id' in query:
                cursor = conn.execute(
                    'DELETE FROM users WHERE user_id = ?',
                    (query['user_id'],)
                )
                conn.commit()
                return {'deleted_count': cursor.rowcount}
            return {'deleted_count': 0}
    
    def count_documents(self, query: Dict) -> int:
        """统计文档数量"""
        with self.db.get_connection() as conn:
            if 'role' in query:
                cursor = conn.execute(
                    'SELECT COUNT(*) FROM users WHERE role = ?',
                    (query['role'],)
                )
            else:
                cursor = conn.execute('SELECT COUNT(*) FROM users')
            
            return cursor.fetchone()[0]
    
    def create_index(self, field: str, unique: bool = False, background: bool = True):
        """创建索引（SQLite中自动处理）"""
        logger.info(f"索引创建请求: {field} (unique={unique})")
        # SQLite会自动为UNIQUE字段创建索引
        pass


class SQLiteAdapter:
    """SQLite适配器，模拟MongoDB接口"""
    
    def __init__(self, db_path: str = "docsgpt.db"):
        self.db = SQLiteDB(db_path)  # 创建数据库实例
        self._collections = {}  # 集合缓存
    
    def __getitem__(self, collection_name: str):
        """获取集合"""
        if collection_name == 'users':
            if 'users' not in self._collections:
                self._collections['users'] = SQLiteUserCollection(self.db)
            return self._collections['users']
        
        # 其他集合可以在这里添加
        raise NotImplementedError(f"Collection {collection_name} not implemented")


# 全局数据库实例
_sqlite_adapter = None

def get_sqlite_adapter() -> SQLiteAdapter:
    """获取SQLite适配器实例"""
    global _sqlite_adapter
    if _sqlite_adapter is None:
        db_path = os.path.join(os.path.dirname(__file__), '..', '..', 'docsgpt.db')
        _sqlite_adapter = SQLiteAdapter(db_path)
        logger.info(f"✅ SQLite适配器初始化完成: {db_path}")
    return _sqlite_adapter
