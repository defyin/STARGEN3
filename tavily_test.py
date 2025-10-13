import os
import json
from tavily import TavilyClient

def main() -> None:
    # Prefer environment variable to avoid hardcoding credentials
    api_key = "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"
    if not api_key:
        raise RuntimeError("缺少 TAVILY_API_KEY，请先设置后再运行。")

    client = TavilyClient(api_key=api_key)

    # Minimal query: answer only
    answer_only = client.search(query="capital of china", search_depth="basic")
    print("=== 简短答案 ===")
    print(answer_only.get("answer"))

    # Rich query with sources
    rich = client.search(
        query="北京天星医疗公司的最新消息",
        search_depth="advanced",
        include_answer=True,
        include_images=False,
        include_raw_content=True,
        max_results=5,
    )
    print("\n=== 结构化结果（含来源） ===")
    print(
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
        )
    )

if __name__ == "__main__":
    main()
