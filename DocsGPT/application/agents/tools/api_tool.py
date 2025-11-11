"""
api_tool.py - 智能代理实现
功能：智能代理实现，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
import json  # JSON数据处理
import logging

import requests  # HTTP请求库
from application.agents.tools.base import Tool

logger = logging.getLogger(__name__)


class APITool(Tool):
    """
    API Tool
    A flexible tool for performing various API actions (e.g., sending messages, retrieving data) via custom user-specified APIs
    """

    def __init__(self, config):
        self.config = config
        self.url = config.get("url", "")
        self.method = config.get("method", "GET")
        self.headers = config.get("headers", {"Content-Type": "application/json"})
        self.query_params = config.get("query_params", {})

    def execute_action(self, action_name, **kwargs):
        return self._make_api_call(
            self.url, self.method, self.headers, self.query_params, kwargs
        )

    def _make_api_call(self, url, method, headers, query_params, body):
        if query_params:
            url = f"{url}?{requests.compat.urlencode(query_params)}"
        # if isinstance(body, dict):
        #     body = json.dumps(body)
        response = None
        try:
            logger.debug("Making API call %s %s body=%s", method, url, body)
            if body == "{}":
                body = None
            response = requests.request(method, url, headers=headers, data=body)
            response.raise_for_status()
            content_type = response.headers.get(
                "Content-Type", "application/json"
            ).lower()
            if "application/json" in content_type:
                try:
                    data = response.json()
                except json.JSONDecodeError as e:
                    logger.warning(
                        "Error decoding JSON response from %s %s: %s", method, url, e
                    )
                    return {
                        "status_code": response.status_code,
                        "message": f"API call returned invalid JSON.  Error: {e}",
                        "data": response.text,
                    }
            elif "text/" in content_type or "application/xml" in content_type:
                data = response.text
            elif not response.content:
                data = None
            else:
                logger.warning("Unsupported content type %s from %s", content_type, url)
                data = response.content

            return {
                "status_code": response.status_code,
                "data": data,
                "message": "API call successful.",
            }
        except requests.exceptions.RequestException as e:
            logger.error("API call failed for %s %s: %s", method, url, e, exc_info=True)
            return {
                "status_code": response.status_code if response else None,
                "message": f"API call failed: {str(e)}",
            }

    def get_actions_metadata(self):
        return []

    def get_config_requirements(self):
        return {}
