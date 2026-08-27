"""上下文管理单元测试：Token 估算 / 消息截断 / 窗口裁剪 / ChatContext。"""
import pytest

from ai.context import (
    ChatContext,
    estimate_message_tokens,
    estimate_messages_tokens,
    estimate_tokens,
    trim_history,
    truncate_message,
)
from ai.prompt import SYSTEM_PROMPT


# ---- Token 估算 ----
def test_estimate_tokens_ascii():
    """英文按 4 字符/token 取整。"""
    assert estimate_tokens("hello world") == 3  # 11 / 4 向上取整


def test_estimate_tokens_chinese():
    """中文按 1 字/token。"""
    assert estimate_tokens("你好世界") == 4
    assert estimate_tokens("你好，世界！") == 6  # 含全角标点（共 6 字符）


def test_estimate_tokens_mixed():
    """中英混合按各自规则累计。"""
    assert estimate_tokens("你好abc") == 3  # 2 + ceil(3/4)


def test_estimate_tokens_empty():
    assert estimate_tokens("") == 0


def test_estimate_message_tokens_includes_overhead():
    """消息估算含角色开销（+4 token）。"""
    message = {"role": "user", "content": "hi"}
    assert estimate_message_tokens(message) == estimate_tokens("hi") + 4


def test_estimate_messages_tokens_sums():
    """消息列表估算为各条之和。"""
    messages = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "你好"}]
    expected = estimate_message_tokens(messages[0]) + estimate_message_tokens(messages[1])
    assert estimate_messages_tokens(messages) == expected


# ---- 长消息截断 ----
def test_truncate_message_short_unchanged():
    assert truncate_message("abc", 10) == ("abc", False)


def test_truncate_message_long_appends_ellipsis():
    content, cut = truncate_message("x" * 100, 10)
    assert cut is True
    assert content == "x" * 10 + "…"
    assert len(content) == 11


def test_truncate_message_zero_max():
    assert truncate_message("abc", 0) == ("", True)
    assert truncate_message("abc", -1) == ("", True)


# ---- 窗口裁剪 ----
def _msg(role: str, index: int) -> dict[str, str]:
    return {"role": role, "content": f"message-{index}"}


def test_trim_history_keeps_recent():
    """超预算时保留最近消息，丢弃更旧的。"""
    history = [_msg("user", i) for i in range(8)]
    window, dropped = trim_history(history, budget=20)
    # 每条 message-N ≈ ceil(10/4)+4 = 7 token；预算 20 可容纳 2 条
    assert [m["content"] for m in window] == ["message-6", "message-7"]
    assert dropped == 6


def test_trim_history_budget_zero_drops_all():
    history = [_msg("user", i) for i in range(3)]
    window, dropped = trim_history(history, budget=0)
    assert window == []
    assert dropped == 3


def test_trim_history_empty():
    assert trim_history([], budget=100) == ([], 0)


def test_trim_history_drops_leading_assistant():
    """窗口首条为 assistant 时一并丢弃，保证以 user 开头。"""
    history = [
        {"role": "user", "content": "x" * 200},
        {"role": "assistant", "content": "x" * 200},
        {"role": "user", "content": "x" * 200},
        {"role": "assistant", "content": "x" * 200},
        {"role": "user", "content": "x" * 200},
    ]
    window, dropped = trim_history(history, budget=110)
    assert window and window[0]["role"] == "user"
    assert dropped >= 3


def test_trim_history_keeps_single_oversized_message():
    """预算小于单条消息时仍保留最后一条（软预算）。"""
    history = [_msg("user", 0)]
    window, dropped = trim_history(history, budget=1)
    assert len(window) == 1
    assert dropped == 0


# ---- ChatContext ----
def test_chat_context_build_basic():
    ctx = ChatContext(system_prompt="你是Lumi", max_tokens=1000, reserve_tokens=0)
    ctx.add_user("你好")
    ctx.add_assistant("你好呀")
    messages = ctx.build()
    assert [m["role"] for m in messages] == ["system", "user", "assistant"]
    assert messages[0]["content"] == "你是Lumi"
    assert ctx.stats.sent_messages == 3
    assert ctx.stats.system_tokens > 0 and ctx.stats.history_tokens > 0


def test_chat_context_default_system_prompt():
    ctx = ChatContext()
    messages = ctx.build()
    assert messages[0]["content"] == SYSTEM_PROMPT


def test_chat_context_memory_block_injected_into_system():
    ctx = ChatContext(system_prompt="你是Lumi", max_tokens=1000, reserve_tokens=0)
    ctx.add_user("帮我安排学习")
    block = "【长期记忆】\n- [事实] 用户是 Python 开发者"
    messages = ctx.build(memory_block=block)
    assert "用户是 Python 开发者" in messages[0]["content"]
    assert messages[0]["content"].startswith("你是Lumi")


def test_chat_context_windowing_trims_oldest():
    """历史超预算时丢弃最旧消息，窗口保留最近并以 user 开头。"""
    ctx = ChatContext(system_prompt="sys", max_tokens=400, reserve_tokens=0, max_message_chars=100)
    for i in range(10):
        ctx.add_user("u" * 80)
        ctx.add_assistant("a" * 80)
    messages = ctx.build()
    stats = ctx.stats
    assert stats.trimmed_messages > 0
    assert stats.sent_messages < 20  # 丢弃了一部分历史
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    assert stats.total_tokens == stats.system_tokens + stats.history_tokens


def test_chat_context_truncates_long_message():
    ctx = ChatContext(system_prompt="sys", max_tokens=1000, reserve_tokens=0, max_message_chars=10)
    ctx.add_user("x" * 100)
    messages = ctx.build()
    assert ctx.stats.truncated_messages == 1
    assert len(messages[1]["content"]) == 11  # 10 字符 + 省略号


def test_chat_context_reset():
    ctx = ChatContext()
    ctx.add_user("你好")
    ctx.reset()
    assert ctx.message_count == 0
    assert [m["role"] for m in ctx.build()] == ["system"]


def test_chat_context_invalid_role_raises():
    ctx = ChatContext()
    with pytest.raises(ValueError):
        ctx.add("system", "非法角色")


def test_chat_context_empty_history():
    ctx = ChatContext(system_prompt="sys")
    messages = ctx.build()
    assert len(messages) == 1
    assert ctx.stats.sent_messages == 1
    assert ctx.stats.history_tokens == 0


def test_chat_context_stats_empty_before_build():
    ctx = ChatContext()
    assert ctx.stats.total_tokens == 0
    assert ctx.stats.sent_messages == 0
