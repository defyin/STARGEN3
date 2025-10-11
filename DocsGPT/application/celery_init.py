"""
celery_init.py - 业务逻辑处理
功能：业务逻辑处理，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
from celery import Celery  # 分布式任务队列
from application.core.settings import settings
from celery.signals import setup_logging  # 分布式任务队列


def make_celery(app_name=__name__):
    celery = Celery(
        app_name,
        broker=settings.CELERY_BROKER_URL,
        backend=settings.CELERY_RESULT_BACKEND,
    )
    celery.conf.update(settings)
    return celery


@setup_logging.connect
def config_loggers(*args, **kwargs):
    from application.core.logging_config import setup_logging

    setup_logging()


celery = make_celery()
