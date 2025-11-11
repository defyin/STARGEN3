#!/usr/bin/env python3
"""
DocsGPT项目批量注释添加工具
功能：为项目中的所有代码文件自动添加中文注释
创建时间：2024年
依赖：标准库ast用于Python代码解析
"""
import os
import re
import ast
import logging
from pathlib import Path
from typing import List, Dict, Optional

try:
    from logging_config import get_logger
except ImportError:  # pragma: no cover - fallback
    def get_logger(name=None):
        logging.basicConfig(level=logging.INFO)
        return logging.getLogger(name)


logger = get_logger(__name__)


class CommentAdder:
    """
    代码注释添加器
    功能：为不同类型的代码文件添加规范化的中文注释
    """
    
    def __init__(self, project_root: str):
        """
        初始化注释添加器
        参数：
            project_root: 项目根目录路径
        """
        self.project_root = Path(project_root)  # 项目根目录
        self.processed_files = []  # 已处理文件列表
        self.skipped_files = []  # 跳过的文件列表
        
        # 文件类型映射
        self.file_types = {
            '.py': 'python',
            '.ts': 'typescript',
            '.tsx': 'typescript',
            '.js': 'javascript',
            '.jsx': 'javascript'
        }
        
        # 需要跳过的文件和目录
        self.skip_patterns = [
            '__pycache__',
            '.git',
            'node_modules',
            '.env',
            '*.pyc',
            '*.min.js',
            'dist/',
            'build/'
        ]

    def should_skip_file(self, file_path: Path) -> bool:
        """
        判断是否应该跳过文件
        参数：
            file_path: 文件路径
        返回：
            bool: 是否跳过
        """
        file_str = str(file_path)  # 转换为字符串路径
        
        # 检查跳过模式
        for pattern in self.skip_patterns:
            if pattern in file_str:  # 如果路径包含跳过模式
                return True
                
        # 检查是否已有详细注释（避免重复处理）
        if file_path.suffix == '.py':
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    # 如果已有中文注释，跳过
                    if '功能：' in content and '创建时间：' in content:
                        return True
            except:
                pass
                
        return False

    def get_python_file_info(self, file_path: Path) -> Dict[str, str]:
        """
        分析Python文件获取基本信息
        参数：
            file_path: Python文件路径
        返回：
            dict: 文件信息字典
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
                
            # 解析AST
            tree = ast.parse(content)
            
            # 分析文件内容
            classes = [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
            functions = [node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]
            imports = []
            
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.extend([alias.name for alias in node.names])
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        imports.append(node.module)
            
            return {
                'classes': classes,
                'functions': functions,
                'imports': imports,
                'type': 'python'
            }
        except Exception as e:
            return {'error': str(e), 'type': 'python'}

    def generate_python_header(self, file_path: Path, file_info: Dict) -> str:
        """
        生成Python文件头部注释
        参数：
            file_path: 文件路径
            file_info: 文件信息
        返回：
            str: 头部注释字符串
        """
        relative_path = file_path.relative_to(self.project_root)  # 获取相对路径
        
        # 根据文件路径推断功能
        path_parts = relative_path.parts
        if 'api' in path_parts:
            functionality = "API接口定义和路由处理"
        elif 'core' in path_parts:
            functionality = "核心功能模块"
        elif 'llm' in path_parts:
            functionality = "大语言模型集成"
        elif 'vectorstore' in path_parts:
            functionality = "向量存储操作"
        elif 'parser' in path_parts:
            functionality = "文档解析处理"
        elif 'agents' in path_parts:
            functionality = "智能代理实现"
        elif 'retriever' in path_parts:
            functionality = "信息检索功能"
        else:
            functionality = "业务逻辑处理"
            
        # 推断主要依赖
        main_deps = []
        if 'flask' in str(file_info.get('imports', [])).lower():
            main_deps.append('Flask Web框架')
        if 'openai' in str(file_info.get('imports', [])).lower():
            main_deps.append('OpenAI API')
        if 'mongo' in str(file_info.get('imports', [])).lower():
            main_deps.append('MongoDB数据库')
        if 'redis' in str(file_info.get('imports', [])).lower():
            main_deps.append('Redis缓存')
            
        deps_str = '、'.join(main_deps) if main_deps else '标准库'
        
        header = f'''"""
{relative_path.name} - {functionality}
功能：{functionality}，处理相关业务逻辑
创建时间：2024年
依赖：{deps_str}
"""'''
        
        return header

    def add_python_comments(self, file_path: Path) -> bool:
        """
        为Python文件添加注释
        参数：
            file_path: Python文件路径
        返回：
            bool: 是否成功添加注释
        """
        try:
            # 读取文件内容
            with open(file_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            # 获取文件信息
            file_info = self.get_python_file_info(file_path)
            
            # 检查是否已有docstring
            has_docstring = False
            if lines and lines[0].strip().startswith('"""'):
                has_docstring = True
            elif len(lines) > 1 and lines[1].strip().startswith('"""'):
                has_docstring = True
                
            # 如果没有docstring，添加头部注释
            if not has_docstring:
                header = self.generate_python_header(file_path, file_info)
                
                # 找到插入位置（在import语句之前）
                insert_pos = 0
                for i, line in enumerate(lines):
                    if line.strip().startswith(('import ', 'from ')):
                        insert_pos = i
                        break
                
                # 插入头部注释
                lines.insert(insert_pos, header + '\n')
            
            # 为主要的import语句添加注释
            self.add_import_comments(lines)
            
            # 写回文件
            with open(file_path, 'w', encoding='utf-8') as f:
                f.writelines(lines)
                
            return True
            
        except Exception as e:
            logger.error("处理文件 %s 时出错: %s", file_path, e, exc_info=True)
            return False

    def add_import_comments(self, lines: List[str]) -> None:
        """
        为import语句添加注释
        参数：
            lines: 文件行列表（会被修改）
        """
        # 常见库的中文说明
        import_comments = {
            'os': '操作系统接口',
            'sys': '系统相关参数和函数',
            'json': 'JSON数据处理',
            'logging': '日志记录',
            'datetime': '日期时间处理',
            'pathlib': '现代路径处理',
            'typing': '类型提示',
            'flask': 'Flask Web框架',
            'requests': 'HTTP请求库',
            'numpy': '数值计算库',
            'pandas': '数据分析库',
            'openai': 'OpenAI API客户端',
            'pymongo': 'MongoDB驱动',
            'redis': 'Redis客户端',
            'celery': '分布式任务队列',
            'jwt': 'JWT令牌处理',
            'bcrypt': '密码哈希',
            'uuid': 'UUID生成器'
        }
        
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith('import ') or stripped.startswith('from '):
                # 检查是否已有注释
                if '#' not in line:
                    # 提取模块名
                    if stripped.startswith('import '):
                        module = stripped.replace('import ', '').split('.')[0].split(' as ')[0]
                    else:
                        module = stripped.split(' import ')[0].replace('from ', '').split('.')[0]
                    
                    # 添加注释
                    if module in import_comments:
                        lines[i] = line.rstrip() + f'  # {import_comments[module]}\n'

    def process_all_files(self) -> None:
        """
        处理所有代码文件
        """
        logger.info("开始批量添加注释...")
        
        # 查找所有代码文件
        code_files = []
        for ext in self.file_types.keys():
            code_files.extend(self.project_root.rglob(f'*{ext}'))
        
        logger.info("找到 %d 个代码文件", len(code_files))
        
        # 处理每个文件
        for file_path in code_files:
            if self.should_skip_file(file_path):
                self.skipped_files.append(str(file_path))
                continue
                
            logger.info("处理文件: %s", file_path.relative_to(self.project_root))
            
            if file_path.suffix == '.py':
                success = self.add_python_comments(file_path)
                if success:
                    self.processed_files.append(str(file_path))
                else:
                    self.skipped_files.append(str(file_path))
            else:
                # 对于TypeScript/JavaScript文件，暂时跳过
                # 可以后续扩展支持
                self.skipped_files.append(str(file_path))
        
        # 输出统计信息
        logger.info("处理完成! 成功处理 %d 个文件，跳过 %d 个", len(self.processed_files), len(self.skipped_files))


def main():
    """
    主函数：执行批量注释添加
    """
    # 获取项目根目录
    project_root = Path(__file__).parent
    
    # 创建注释添加器
    comment_adder = CommentAdder(str(project_root))
    
    # 处理所有文件
    comment_adder.process_all_files()


if __name__ == "__main__":
    main()
