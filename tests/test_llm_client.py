"""LLM 客户端单元测试。

通过 monkeypatch `_post_json` 模拟网络响应，不发起真实请求；
传输层（urllib）错误分支用直接构造 LLMError 验证。
"""
import pytest

from ai.llm_client import LLMError, LLMNotConfiguredError, LLMClient
from core.config import AIConfig

API_KEY = "test-key-123"
BASE_URL = "https://api.deepseek.com"


def _config(**overrides) -> AIConfig:
    values = {"provider": "deepseek", "base_url": BASE_URL, "api_key": API_KEY,
              "model": "deepseek-chat"}
    values.update(overrides)
    return AIConfig(**values)


def _ok_response(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def test_not_configured_raises():
    """未配置 API Key 时抛出 LLMNotConfiguredError。"""
    client = LLMClient(_config(api_key=""))
    with pytest.raises(LLMNotConfiguredError):
        client.chat([{"role": "user", "content": "你好"}])


def test_chat_success(monkeypatch):
    """正常对话返回文本。"""
    client = LLMClient(_config())
    captured = {}

    def fake_post(url, body, headers):
        captured["url"] = url
        captured["auth"] = headers.get("Authorization")
        return _ok_response("你好！有什么可以帮你？")

    monkeypatch.setattr(client, "_post_json", fake_post)
    reply = client.chat([{"role": "user", "content": "你好"}])
    assert reply == "你好！有什么可以帮你？"
    assert captured["url"].endswith("/chat/completions")
    assert captured["auth"] == f"Bearer {API_KEY}"


def test_chat_json_parses_fenced_json(monkeypatch):
    """JSON 输出带 ```json 围栏时正确解析。"""
    client = LLMClient(_config())
    monkeypatch.setattr(
        client, "_post_json",
        lambda url, body, headers: _ok_response(
            '```json\n{"action": "create_task", "task": "学习"}\n```'
        ),
    )
    data = client.chat_json([{"role": "user", "content": "解析"}])
    assert data["action"] == "create_task"
    assert data["task"] == "学习"


def test_chat_json_parses_noisy_output(monkeypatch):
    """JSON 前后有解释文字时容错解析。"""
    client = LLMClient(_config())
    monkeypatch.setattr(
        client, "_post_json",
        lambda url, body, headers: _ok_response(
            '好的，解析结果如下：\n{"action": "chat"}\n以上。'
        ),
    )
    assert client.chat_json([{"role": "user", "content": "x"}]) == {"action": "chat"}


def test_retry_then_success(monkeypatch):
    """可重试错误（5xx）重试后成功。"""
    client = LLMClient(_config())
    calls = {"n": 0}

    def fake_post(url, body, headers):
        calls["n"] += 1
        if calls["n"] == 1:
            raise LLMError("HTTP 500", retryable=True)
        return _ok_response("重试成功")

    monkeypatch.setattr(client, "_post_json", fake_post)
    reply = client.chat([{"role": "user", "content": "hi"}])
    assert reply == "重试成功"
    assert calls["n"] == 2


def test_no_retry_on_4xx(monkeypatch):
    """不可重试错误（4xx）立即失败。"""
    client = LLMClient(_config())
    calls = {"n": 0}

    def fake_post(url, body, headers):
        calls["n"] += 1
        raise LLMError("HTTP 400", retryable=False)

    monkeypatch.setattr(client, "_post_json", fake_post)
    with pytest.raises(LLMError):
        client.chat([{"role": "user", "content": "hi"}])
    assert calls["n"] == 1


def test_retry_exhausted_raises(monkeypatch):
    """重试耗尽后抛出 LLMError。"""
    client = LLMClient(_config())
    calls = {"n": 0}

    def fake_post(url, body, headers):
        calls["n"] += 1
        raise LLMError("网络错误", retryable=True)

    monkeypatch.setattr(client, "_post_json", fake_post)
    with pytest.raises(LLMError):
        client.chat([{"role": "user", "content": "hi"}])
    assert calls["n"] == 3  # 初始 + 2 次重试


def test_parse_json_edge_cases():
    """静态解析方法边界。"""
    assert LLMClient._parse_json('{"a": 1}') == {"a": 1}
    assert LLMClient._parse_json('前缀 {"a": 1} 后缀') == {"a": 1}
    assert LLMClient._parse_json('```json\n{"a": [1, 2]}\n```') == {"a": [1, 2]}
    with pytest.raises(json_error()):
        LLMClient._parse_json("不是 JSON")


def json_error():
    import json

    return json.JSONDecodeError
