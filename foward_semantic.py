# Python 示例 - 论文搜索
import os

import requests

try:
    from logging_config import get_logger
except ImportError:  # pragma: no cover - fallback
    import logging

    def get_logger(name=None):
        logging.basicConfig(level=logging.INFO)
        return logging.getLogger(name)


logger = get_logger(__name__)


def search_papers(query, api_key, limit=10):
    url = "https://lifuai.com/api/v1/graph/v1/paper/search"
    params = {
        "query": query,
        "limit": limit,
        "fields": "title,authors,year,abstract,citationCount,venue,openAccessPdf",
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        response = requests.get(url, params=params, headers=headers)
        response.raise_for_status()

        data = response.json()
        logger.info("找到 %s 篇相关论文", data.get("total"))

        for paper in data.get("data", []):
            logger.info(
                "标题:%s | 作者:%s | 年份:%s | 期刊:%s | 引用:%s | 开放获取:%s",
                paper.get("title", "N/A"),
                ", ".join([a["name"] for a in paper.get("authors", [])]),
                paper.get("year", "N/A"),
                paper.get("venue", "N/A"),
                paper.get("citationCount", 0),
                "是" if paper.get("openAccessPdf") else "否",
            )

    except requests.exceptions.RequestException as e:
        logger.error("Forward Semantic 请求失败: %s", e, exc_info=True)


if __name__ == "__main__":
    DEMO_API_KEY = os.getenv("FORWARD_SEMANTIC_API_KEY", "")
    if not DEMO_API_KEY:
        logger.error("请提供FORWARD_SEMANTIC_API_KEY环境变量以运行示例")
    else:
        search_papers("transformer neural network", DEMO_API_KEY, limit=5)
