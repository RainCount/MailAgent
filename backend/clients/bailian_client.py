"""
Alibaba Bailian Platform AI Client (OpenAI-compatible)
Implements interactions via OpenAI SDK using a configurable base_url.
"""

from typing import Dict, List, Any, Optional
import logging
import json
import importlib

logger = logging.getLogger(__name__)


class BailianClient:
    """Client for Alibaba Bailian (DashScope) OpenAI-compatible API.

    This wraps the official OpenAI Python SDK with a custom base_url, so we can
    switch providers easily by configuration while keeping the same interface.
    """

    def __init__(self, api_key: str, api_endpoint: str, model: str = "qwen-plus"):
        self.api_key = api_key
        self.api_endpoint = api_endpoint.rstrip("/")
        self.model = model
        # Initialize OpenAI-compatible client
        try:
            openai_mod = importlib.import_module("openai")
            self.client = openai_mod.OpenAI(
                api_key=self.api_key, base_url=self.api_endpoint
            )
        except Exception as e:  # pragma: no cover
            raise ImportError(
                "Failed to import or initialize openai client. Please install with `pip install openai`"
            ) from e

    def chat_completion(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        stream: bool = False,
        tools: Optional[List[Dict[str, Any]]] = None,
        response_format: Optional[Dict[str, Any]] = None,
        extra_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Call chat completion API (OpenAI-compatible).

        Returns a dict in the common OpenAI schema subset so existing callers
        can access response["choices"][0]["message"]["content"].
        """
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if response_format:
            # Supported by many OpenAI-compatible providers; ignored if not supported
            kwargs["response_format"] = response_format

        # Ensure no-thinking by default; allow caller to merge/override
        final_extra_body: Dict[str, Any] = {"enable_thinking": False}
        if extra_body:
            final_extra_body.update(extra_body)
        kwargs["extra_body"] = final_extra_body

        try:
            if stream:
                stream_resp = self.client.chat.completions.create(stream=True, **kwargs)
                content_parts: List[str] = []
                final_tool_calls: Any = None
                for event in stream_resp:
                    try:
                        delta = event.choices[0].delta  # type: ignore[attr-defined]
                        if getattr(delta, "content", None):
                            content_parts.append(delta.content)
                        # If tool calls streaming is supported, capture (provider dependent)
                        if getattr(delta, "tool_calls", None):
                            final_tool_calls = delta.tool_calls
                    except Exception:
                        # be tolerant to provider variations
                        pass
                full_content = "".join(content_parts)
                return {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": full_content,
                                **(
                                    {"tool_calls": final_tool_calls}
                                    if final_tool_calls
                                    else {}
                                ),
                            },
                            "finish_reason": "stop",
                        }
                    ]
                }
            else:
                resp = self.client.chat.completions.create(**kwargs)
                # Convert to a minimal dict structure used by callers
                choice = resp.choices[0]
                msg = choice.message
                out = {
                    "choices": [
                        {
                            "message": {
                                "role": getattr(msg, "role", "assistant"),
                                "content": getattr(msg, "content", None),
                            },
                            "finish_reason": getattr(choice, "finish_reason", None),
                        }
                    ]
                }
                # Include tool calls if present
                if getattr(msg, "tool_calls", None):
                    out["choices"][0]["message"]["tool_calls"] = msg.tool_calls  # type: ignore[index]
                return out
        except Exception as e:
            logger.error(f"Failed to call Bailian(OpenAI-compatible) API: {e}")
            raise

    def generate_json_response(
        self, system_prompt: str, user_message: str, temperature: float = 0.7
    ) -> Dict[str, Any]:
        """
        Generate structured JSON response.

        Attempts to coerce the assistant content into JSON; if the model returns
        extra text around JSON, tries a lenient extraction.
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]

        # Prefer JSON mode if provider supports it (silently ignored otherwise)
        response = self.chat_completion(
            messages,
            temperature=temperature,
            response_format={"type": "json_object"},
        )

        try:
            content = response["choices"][0]["message"]["content"]
            if content is None:
                raise ValueError("empty_content")
            return json.loads(content)
        except Exception:
            # Lenient JSON extraction fallback
            try:
                content = response["choices"][0]["message"].get("content") or ""
                start = content.find("{")
                end = content.rfind("}")
                if start != -1 and end != -1 and end > start:
                    return json.loads(content[start : end + 1])
            except Exception as e2:
                logger.error(f"Failed to parse JSON response: {e2}")
            raise

    def call_with_tools(
        self,
        messages: List[Dict[str, str]],
        tools: List[Dict[str, Any]],
        temperature: float = 0.7,
    ) -> Dict[str, Any]:
        """
        Call LLM with tool/function calling capability.
        """
        return self.chat_completion(
            messages=messages, tools=tools, temperature=temperature
        )
