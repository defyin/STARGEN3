#!/usr/bin/env python3
"""
DocsGPT前端代码批量注释添加工具
功能：为TypeScript/JavaScript文件自动添加中文注释
创建时间：2024年
依赖：标准库re用于正则表达式处理
"""
import os
import re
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


class FrontendCommentAdder:
    """
    前端代码注释添加器
    功能：为React/TypeScript/JavaScript文件添加规范化的中文注释
    """
    
    def __init__(self, project_root: str):
        """
        初始化前端注释添加器
        参数：
            project_root: 项目根目录路径
        """
        self.project_root = Path(project_root)  # 项目根目录
        self.processed_files = []  # 已处理文件列表
        self.skipped_files = []  # 跳过的文件列表
        
        # 前端文件扩展名
        self.frontend_extensions = ['.ts', '.tsx', '.js', '.jsx']
        
        # 需要跳过的文件和目录
        self.skip_patterns = [
            'node_modules',
            '.git',
            'dist',
            'build',
            '.min.js',
            '.min.ts',
            'vendor',
            'lib'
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
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
                # 如果已有中文注释，跳过
                if '功能：' in content and '创建时间：' in content:
                    return True
        except:
            pass
                
        return False

    def analyze_frontend_file(self, file_path: Path) -> Dict[str, any]:
        """
        分析前端文件获取基本信息
        参数：
            file_path: 前端文件路径
        返回：
            dict: 文件信息字典
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            info = {
                'is_react': False,
                'is_component': False,
                'is_hook': False,
                'is_api': False,
                'is_util': False,
                'imports': [],
                'exports': [],
                'functions': [],
                'components': []
            }
            
            # 检查是否是React文件
            if 'import React' in content or 'from \'react\'' in content:
                info['is_react'] = True
            
            # 检查是否是组件文件
            if re.search(r'export\s+(default\s+)?function\s+[A-Z]', content) or \
               re.search(r'const\s+[A-Z]\w*\s*=.*=>', content):
                info['is_component'] = True
            
            # 检查是否是Hook文件
            if 'use' in file_path.name.lower() or re.search(r'function\s+use[A-Z]', content):
                info['is_hook'] = True
            
            # 检查是否是API文件
            if 'api' in file_path.name.lower() or 'fetch' in content or 'axios' in content:
                info['is_api'] = True
            
            # 检查是否是工具文件
            if 'util' in file_path.name.lower() or 'helper' in file_path.name.lower():
                info['is_util'] = True
            
            # 提取导入
            import_matches = re.findall(r'import\s+.*?from\s+[\'"]([^\'"]+)[\'"]', content)
            info['imports'] = import_matches
            
            # 提取函数名
            function_matches = re.findall(r'(?:export\s+)?(?:const\s+|function\s+)(\w+)', content)
            info['functions'] = function_matches
            
            return info
            
        except Exception as e:
            return {'error': str(e)}

    def generate_frontend_header(self, file_path: Path, file_info: Dict) -> str:
        """
        生成前端文件头部注释
        参数：
            file_path: 文件路径
            file_info: 文件信息
        返回：
            str: 头部注释字符串
        """
        relative_path = file_path.relative_to(self.project_root)  # 获取相对路径
        file_name = file_path.name  # 文件名
        
        # 根据文件信息推断功能
        if file_info.get('is_component'):
            functionality = "React组件定义"
        elif file_info.get('is_hook'):
            functionality = "React自定义Hook"
        elif file_info.get('is_api'):
            functionality = "API接口调用"
        elif file_info.get('is_util'):
            functionality = "工具函数库"
        elif 'store' in str(relative_path).lower():
            functionality = "状态管理"
        elif 'type' in str(relative_path).lower():
            functionality = "TypeScript类型定义"
        elif 'config' in str(relative_path).lower():
            functionality = "配置文件"
        else:
            functionality = "业务逻辑处理"
        
        # 推断主要依赖
        main_deps = []
        imports = file_info.get('imports', [])
        if any('react' in imp.lower() for imp in imports):
            main_deps.append('React框架')
        if any('axios' in imp.lower() for imp in imports):
            main_deps.append('Axios HTTP客户端')
        if any('redux' in imp.lower() for imp in imports):
            main_deps.append('Redux状态管理')
        if any('router' in imp.lower() for imp in imports):
            main_deps.append('React Router路由')
            
        deps_str = '、'.join(main_deps) if main_deps else 'TypeScript/JavaScript标准库'
        
        # 根据文件扩展名选择注释格式
        if file_path.suffix in ['.ts', '.tsx']:
            header = f'''/**
 * {file_name} - {functionality}
 * 功能：{functionality}，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：{deps_str}
 */'''
        else:
            header = f'''/**
 * {file_name} - {functionality}
 * 功能：{functionality}，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：{deps_str}
 */'''
        
        return header

    def add_frontend_comments(self, file_path: Path) -> bool:
        """
        为前端文件添加注释
        参数：
            file_path: 前端文件路径
        返回：
            bool: 是否成功添加注释
        """
        try:
            # 读取文件内容
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # 获取文件信息
            file_info = self.analyze_frontend_file(file_path)
            
            # 检查是否已有头部注释
            has_header_comment = content.strip().startswith('/**') or content.strip().startswith('//')
            
            # 如果没有头部注释，添加
            if not has_header_comment:
                header = self.generate_frontend_header(file_path, file_info)
                content = header + '\n\n' + content
            
            # 为主要的import语句添加注释
            content = self.add_import_comments_to_content(content)
            
            # 为主要函数添加注释
            content = self.add_function_comments_to_content(content, file_info)
            
            # 写回文件
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)
                
            return True
            
        except Exception as e:
            logger.error("处理文件 %s 时出错: %s", file_path, e, exc_info=True)
            return False

    def add_import_comments_to_content(self, content: str) -> str:
        """
        为import语句添加注释
        参数：
            content: 文件内容
        返回：
            str: 添加注释后的内容
        """
        # 常见前端库的中文说明
        import_comments = {
            'react': 'React核心库',
            'react-dom': 'React DOM操作',
            'react-router': 'React路由',
            'axios': 'HTTP请求库',
            'lodash': '工具函数库',
            'moment': '日期处理库',
            'antd': 'Ant Design UI组件库',
            'styled-components': 'CSS-in-JS样式库',
            'redux': 'Redux状态管理',
            'zustand': 'Zustand状态管理',
            'typescript': 'TypeScript类型系统'
        }
        
        lines = content.split('\n')
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith('import ') and '//' not in line and '/*' not in line:
                # 提取模块名
                match = re.search(r'from\s+[\'"]([^\'"]+)[\'"]', stripped)
                if match:
                    module = match.group(1).split('/')[0]
                    if module in import_comments:
                        lines[i] = line + f'  // {import_comments[module]}'
        
        return '\n'.join(lines)

    def add_function_comments_to_content(self, content: str, file_info: Dict) -> str:
        """
        为主要函数添加注释
        参数：
            content: 文件内容
            file_info: 文件信息
        返回：
            str: 添加注释后的内容
        """
        # 为React组件添加注释
        if file_info.get('is_component'):
            # 查找组件定义并添加注释
            content = re.sub(
                r'(export\s+default\s+function\s+\w+)',
                r'// React组件：处理UI渲染和用户交互\n\1',
                content
            )
        
        return content

    def process_all_frontend_files(self) -> None:
        """
        处理所有前端代码文件
        """
        logger.info("开始为前端文件批量添加注释...")
        
        # 查找所有前端代码文件
        frontend_files = []
        for ext in self.frontend_extensions:
            frontend_files.extend(self.project_root.rglob(f'*{ext}'))
        
        logger.info("找到 %d 个前端代码文件", len(frontend_files))
        
        # 处理每个文件
        for file_path in frontend_files:
            if self.should_skip_file(file_path):
                self.skipped_files.append(str(file_path))
                continue
                
            logger.info("处理文件: %s", file_path.relative_to(self.project_root))
            
            success = self.add_frontend_comments(file_path)
            if success:
                self.processed_files.append(str(file_path))
            else:
                self.skipped_files.append(str(file_path))
        
        # 输出统计信息
        logger.info(
            "前端文件处理完成! 成功:%d, 跳过:%d",
            len(self.processed_files),
            len(self.skipped_files),
        )


def main():
    """
    主函数：执行前端文件批量注释添加
    """
    # 获取项目根目录
    project_root = Path(__file__).parent
    
    # 创建前端注释添加器
    comment_adder = FrontendCommentAdder(str(project_root))
    
    # 处理所有前端文件
    comment_adder.process_all_frontend_files()


if __name__ == "__main__":
    main()
