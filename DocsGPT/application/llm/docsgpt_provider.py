"""
docsgpt_provider.py - 大语言模型集成
功能：大语言模型集成，处理相关业务逻辑
创建时间：2024年
依赖：OpenAI API
"""
import json  # JSON数据处理
import logging

from openai import OpenAI

from application.core.settings import settings
from application.llm.base import BaseLLM


logger = logging.getLogger(__name__)


class DocsGPTAPILLM(BaseLLM):

    def __init__(self, api_key=None, user_api_key=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.primary_model = settings.LLM_NAME or "docsgpt"
        self.primary_client = OpenAI(
            api_key=settings.DOCSGPT_PUBLIC_API_KEY,
            base_url=settings.DOCSGPT_PUBLIC_BASE_URL,
        )
        fallback_key = settings.CHAT_FALLBACK_LLM_API_KEY
        fallback_base_url = settings.CHAT_FALLBACK_LLM_BASE_URL
        fallback_model = settings.CHAT_FALLBACK_LLM_MODEL or self.primary_model
        if fallback_key and fallback_base_url:
            self.fallback_client = OpenAI(
                api_key=fallback_key,
                base_url=fallback_base_url,
            )
            self.fallback_model = fallback_model
        else:
            self.fallback_client = None
            self.fallback_model = None
        self.user_api_key = user_api_key
        self.api_key = api_key

    def _clean_messages_openai(self, messages):
        cleaned_messages = []
        for message in messages:
            role = message.get("role")
            content = message.get("content")

            if role == "model":
                role = "assistant"

            if role and content is not None:
                if isinstance(content, str):
                    cleaned_messages.append({"role": role, "content": content})
                elif isinstance(content, list):
                    for item in content:
                        if "text" in item:
                            cleaned_messages.append(
                                {"role": role, "content": item["text"]}
                            )
                        elif "function_call" in item:
                            tool_call = {
                                "id": item["function_call"]["call_id"],
                                "type": "function",
                                "function": {
                                    "name": item["function_call"]["name"],
                                    "arguments": json.dumps(
                                        item["function_call"]["args"]
                                    ),
                                },
                            }
                            cleaned_messages.append(
                                {
                                    "role": "assistant",
                                    "content": None,
                                    "tool_calls": [tool_call],
                                }
                            )
                        elif "function_response" in item:
                            cleaned_messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": item["function_response"][
                                        "call_id"
                                    ],
                                    "content": json.dumps(
                                        item["function_response"]["response"]["result"]
                                    ),
                                }
                            )
                        else:
                            raise ValueError(
                                f"Unexpected content dictionary format: {item}"
                            )
                else:
                    raise ValueError(f"Unexpected content type: {type(content)}")

        return cleaned_messages

    def _raw_gen(
        self,
        baseself,
        model,
        messages,
        stream=False,
        tools=None,
        engine=settings.AZURE_DEPLOYMENT_NAME,
        **kwargs,
    ):
        return self._generate_with_fallback(
            messages, tools=tools, **kwargs
        )

    def _raw_gen_stream(
        self,
        baseself,
        model,
        messages,
        stream=True,
        tools=None,
        engine=settings.AZURE_DEPLOYMENT_NAME,
        **kwargs,
    ):
        yield from self._stream_with_fallback(
            messages, tools=tools, **kwargs
        )

    def _supports_tools(self):
        return True

    def _invoke_client(self, client, model, messages, stream, tools, **kwargs):
        if not client:
            raise RuntimeError("LLM client is not configured")
        if tools:
            return client.chat.completions.create(
                model=model,
                messages=messages,
                stream=stream,
                tools=tools,
                **kwargs,
            )
        return client.chat.completions.create(
            model=model,
            messages=messages,
            stream=stream,
            **kwargs,
        )

    def _generate_with_fallback(self, messages, tools=None, **kwargs):
        cleaned = self._clean_messages_openai(messages)
        try:
            response = self._invoke_client(
                self.primary_client,
                self.primary_model,
                cleaned,
                False,
                tools,
                **kwargs,
            )
            if tools:
                return response.choices[0]
            return response.choices[0].message.content
        except Exception as exc:
            logger.warning(
                "Primary DocsGPT LLM call failed (%s). Trying fallback.", exc
            )
            if not self.fallback_client:
                raise
            response = self._invoke_client(
                self.fallback_client,
                self.fallback_model,
                cleaned,
                False,
                tools,
                **kwargs,
            )
            if tools:
                return response.choices[0]
            return response.choices[0].message.content

    def _stream_with_fallback(self, messages, tools=None, **kwargs):
        cleaned = self._clean_messages_openai(messages)

        def iterate(response):
            for line in response:
                if (
                    len(line.choices) > 0
                    and line.choices[0].delta.content is not None
                    and len(line.choices[0].delta.content) > 0
                ):
                    yield line.choices[0].delta.content
                elif len(line.choices) > 0:
                    yield line.choices[0]

        try:
            primary_stream = self._invoke_client(
                self.primary_client,
                self.primary_model,
                cleaned,
                True,
                tools,
                **kwargs,
            )
            yield from iterate(primary_stream)
        except Exception as exc:
            logger.warning(
                "Primary DocsGPT streaming failed (%s). Trying fallback.", exc
            )
            if not self.fallback_client:
                raise
            fallback_stream = self._invoke_client(
                self.fallback_client,
                self.fallback_model,
                cleaned,
                True,
                tools,
                **kwargs,
            )
            yield from iterate(fallback_stream)
