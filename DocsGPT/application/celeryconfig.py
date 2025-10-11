"""
celeryconfig.py - 业务逻辑处理
功能：业务逻辑处理，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
import os  # 操作系统接口

broker_url = os.getenv("CELERY_BROKER_URL")
result_backend = os.getenv("CELERY_RESULT_BACKEND")

task_serializer = 'json'
result_serializer = 'json'
accept_content = ['json']
