"""LLM 客户端：DeepSeek（OpenAI 兼容）HTTP 调用。

实现说明：
- 传输层基于 Python 标准库 urllib，零第三方依赖
  （即使网络受限/无法安装额外包也能运行与测试）；
- base_url / api_key / model 来自 Config.ai；
- chat() 为同步调用（调用方应置于工作线程），内置超时与有限重试；
- chat_json() 请求结构化输出并容错解析（剥离 ```json 代码块 / 噪音）；
- 未配置 API Key 时抛 LLMNotConfiguredError，由上层降级为本地能力；
- Provider 抽象：DeepSeek 与 OpenAI 同一协议，仅 base_url/model 不同。
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Any

from core.config import AIConfig

DEFAULT_TIMEOUT = 30.0
MAX_RETRIES = 2
RETRY_BACKOFF = 1.0  # 秒


class LLMError(Exception):
    """LLM 调用错误基类。"""

    def __init__(self, message: str, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable  # 是否值得重试


class LLMNotConfiguredError(LLMError):
    """未配置 API Key。"""

    def __init__(self, message: str) -> None:
        super().__init__(message, retryable=False)


class LLMClient:
    """OpenAI 兼容的 LLM 客户端。"""

    def __init__(self, config: AIConfig, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.config = config
        self.timeout = timeout

    def is_configured(self) -> bool:
        """是否已配置 API Key。"""
        return bool(self.config.api_key)

    # ---- 对话 ----
    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
    ) -> str:
        """普通对话，返回助手回复文本。"""
        data = self._complete(messages, temperature, max_tokens)
        return data["choices"][0]["message"]["content"]

    def chat_json(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> dict[str, Any]:
        """请求 JSON 输出并解析为 dict。"""
        data = self._complete(messages, temperature, max_tokens)
        content = data["choices"][0]["message"]["content"]
        return self._parse_json(content)

    # ---- 内部 ----
    def _complete(
        self,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        """发起补全请求，带超时与重试。"""
        if not self.is_configured():
            raise LLMNotConfiguredError("未配置 API Key（config.yaml -> ai.api_key）")

        url = self.config.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.config.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        last_error: Exception | None = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                return self._post_json(url, body, headers)
            except LLMError as exc:
                last_error = exc
                if not exc.retryable:
                    break  # 4xx（除 429）不重试
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF * (attempt + 1))
        raise LLMError(f"LLM 调用失败: {last_error}") from last_error

    def _post_json(
        self, url: str, body: bytes, headers: dict[str, str]
    ) -> dict[str, Any]:
        """POST JSON 并解析响应（可被测试替换以模拟网络）。"""
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:200]
            retryable = exc.code >= 500 or exc.code == 429
            raise LLMError(f"HTTP {exc.code}: {detail}", retryable=retryable) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise LLMError(f"网络错误: {exc}", retryable=True) from exc

    @staticmethod
    def _parse_json(content: str) -> dict[str, Any]:
        """容错解析 JSON：剥离代码块围栏与前后噪音。"""
        text = content.strip()
        fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
        if fence:
            text = fence.group(1)
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
        return json.loads(text)
