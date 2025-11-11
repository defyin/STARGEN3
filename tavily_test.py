import json
import os

try:
    from logging_config import get_logger
except ImportError:  # pragma: no cover - fallback
    import logging

    def get_logger(name=None):
        logging.basicConfig(level=logging.INFO)
        return logging.getLogger(name)

from tavily import TavilyClient

logger = get_logger(__name__)


def main() -> None:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        raise RuntimeError("缺少 TAVILY_API_KEY，请先设置后再运行。")

    client = TavilyClient(api_key=api_key)

    answer_only = client.search(query="capital of china", search_depth="basic")
    logger.info("简短答案: %s", answer_only.get("answer"))

    rich = client.search(
        query="北京天星医疗公司的最新消息",
        search_depth="advanced",
        include_answer=True,
        include_images=False,
        include_raw_content=True,
        max_results=5,
    )
    logger.info(
        "结构化结果: %s",
        json.dumps(
            {
                "answer": rich.get("answer"),
                "results": [
                    {"url": r.get("url"), "title": r.get("title")}
                    for r in rich.get("results", [])
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
    )


if __name__ == "__main__":
    main()
