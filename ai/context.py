"""对话上下文管理：Token 估算、消息窗口裁剪与长消息截断。

工作原则（Token 消耗 / 上下文管理 / 响应速度 / 可扩展性）：
1. 统一估算：启发式 Token 计数（中文≈1字/token、其余≈4字符/token），
   零第三方依赖、毫秒级，满足预算控制需要（非计费精确值）；
2. 滑动窗口：超出预算时丢弃最旧的历史消息，保留最近对话；
3. 长消息截断：单条消息超长时先截断，防止单条消息独占上下文；
4. 可配置：预算 / 单条上限 / 保留区可调，各策略函数可独立复用。

使用示例::

    ctx = ChatContext(system_prompt="你是 Lumi 助手", max_tokens=8192)
    ctx.add_user("你好")
    ctx.add_assistant("你好！有什么可以帮你？")
    messages = ctx.build()   # [system, ...最近窗口内消息]（自动裁剪）
    ctx.reset()              # 清空历史（保留配置）
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from ai.prompt import SYSTEM_PROMPT

# ---- 估算参数 ----
CHARS_PER_TOKEN = 4.0          # 非中文（ASCII/数字/符号）每 token 字符数
MESSAGE_OVERHEAD_TOKENS = 4    # 每条消息的角色/格式开销（保守估）

# ---- 默认预算 ----
DEFAULT_MAX_TOKENS = 8192          # 单轮历史预算（deepseek-chat 64K，取 1/8 保守值）
DEFAULT_RESERVE_TOKENS = 2048      # 为系统提示/记忆注入/模型回复预留
DEFAULT_MAX_MESSAGE_CHARS = 2000   # 单条消息字符上限（截断保护）
_MIN_HISTORY_BUDGET = 256          # 历史预算下限（极小预算时也不清零）

# 中文字符范围：CJK 标点 \u3000-\u303f、CJK 统一表意 \u4e00-\u9fff、全角符号 \uff00-\uffef
_CJK_RE = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")


# ---- Token 估算 ----
def estimate_tokens(text: str) -> int:
    """启发式估算文本 token 数（中文≈1字/token，其余≈4字符/token）。"""
    if not text:
        return 0
    cjk = len(_CJK_RE.findall(text))
    other = max(0, len(text) - cjk)
    return cjk + math.ceil(other / CHARS_PER_TOKEN)


def estimate_message_tokens(message: dict[str, str]) -> int:
    """估算单条消息 token（含角色开销）。"""
    return estimate_tokens(message.get("content") or "") + MESSAGE_OVERHEAD_TOKENS


def estimate_messages_tokens(messages: list[dict[str, str]]) -> int:
    """估算消息列表总 token。"""
    return sum(estimate_message_tokens(m) for m in messages)


# ---- 消息处理策略 ----
def truncate_message(content: str, max_chars: int) -> tuple[str, bool]:
    """截断超长消息，返回 (内容, 是否截断)。

    截断时追加省略号，保留信息信号；空内容不处理。
    """
    if not content or len(content) <= max_chars:
        return content, False
    if max_chars <= 0:
        return "", True
    return content[:max_chars] + "…", True


def trim_history(
    history: list[dict[str, str]],
    budget: int,
) -> tuple[list[dict[str, str]], int]:
    """按 token 预算裁剪历史：保留最近消息，返回 (窗口内消息, 丢弃条数)。

    策略（滑动窗口）：
    - 从尾部向前累积，超出预算即停，丢弃更旧的消息；
    - 窗口首条若为 assistant 则一并丢弃，保证以 user 开头（角色序列合法）。
    """
    if not history:
        return [], 0
    if budget <= 0:
        return [], len(history)
    used = 0
    start = len(history)
    for index in range(len(history) - 1, -1, -1):
        tokens = estimate_message_tokens(history[index])
        if used + tokens > budget and index < len(history) - 1:
            break  # 至少保留最后一条（单条即使超预算也保留）
        used += tokens
        start = index
    window = history[start:]
    dropped = start
    while window and window[0].get("role") == "assistant":
        window.pop(0)
        dropped += 1
    return window, dropped


# ---- 会话上下文 ----
@dataclass
class ContextStats:
    """一次 build() 的上下文统计（用于观测与调优）。"""

    system_tokens: int = 0        # 系统提示 token
    history_tokens: int = 0       # 窗口内历史 token
    total_tokens: int = 0         # 发送给 LLM 的总 token
    sent_messages: int = 0        # 发送的消息条数（含系统）
    trimmed_messages: int = 0     # 因超预算被丢弃的历史条数
    truncated_messages: int = 0   # 因超长被截断的历史条数


class ChatContext:
    """有界对话上下文：系统提示 + 滑动窗口历史。

    职责：
    - 追加 user / assistant 消息；
    - build() 时统一做「单条截断 + 窗口裁剪 + 记忆注入」后返回消息列表；
    - stats 暴露每次构建的预算使用情况，便于评估 Token 消耗。
    """

    def __init__(
        self,
        system_prompt: str = SYSTEM_PROMPT,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        reserve_tokens: int = DEFAULT_RESERVE_TOKENS,
        max_message_chars: int = DEFAULT_MAX_MESSAGE_CHARS,
    ) -> None:
        self.system_prompt = system_prompt
        self.max_tokens = max_tokens
        self.reserve_tokens = reserve_tokens
        self.max_message_chars = max_message_chars
        self._history: list[dict[str, str]] = []

    # ---- 写入 ----
    def add(self, role: str, content: str) -> None:
        """追加一条消息（role: user / assistant）。"""
        if role not in ("user", "assistant"):
            raise ValueError(f"非法角色: {role!r}（仅支持 user/assistant）")
        self._history.append({"role": role, "content": content})

    def add_user(self, text: str) -> None:
        self.add("user", text)

    def add_assistant(self, text: str) -> None:
        self.add("assistant", text)

    def reset(self) -> None:
        """清空历史（保留配置）。"""
        self._history.clear()

    @property
    def history(self) -> list[dict[str, str]]:
        """原始历史（只读视图）。"""
        return list(self._history)

    @property
    def message_count(self) -> int:
        return len(self._history)

    # ---- 构建 ----
    def build(self, memory_block: str | None = None) -> list[dict[str, str]]:
        """构建发送给 LLM 的消息列表（自动截断 + 裁剪 + 记忆注入）。

        :param memory_block: 可选的长期记忆文本（见 ai.memory.build_memory_block），
                             非空时追加到系统提示末尾。
        """
        system = self.system_prompt
        if memory_block:
            system = f"{system}\n\n{memory_block.strip()}"

        # 1. 单条截断
        window: list[dict[str, str]] = []
        truncated = 0
        for message in self._history:
            content, cut = truncate_message(message["content"], self.max_message_chars)
            if cut:
                truncated += 1
            window.append({"role": message["role"], "content": content})

        # 2. 窗口裁剪（预算 = 总预算 - 系统提示 - 预留）
        system_tokens = estimate_tokens(system)
        budget = max(
            _MIN_HISTORY_BUDGET,
            self.max_tokens - system_tokens - self.reserve_tokens,
        )
        window, dropped = trim_history(window, budget)

        messages: list[dict[str, str]] = [
            {"role": "system", "content": system},
            *window,
        ]
        self._last_stats = ContextStats(
            system_tokens=system_tokens,
            history_tokens=estimate_messages_tokens(window),
            total_tokens=system_tokens + estimate_messages_tokens(window),
            sent_messages=len(messages),
            trimmed_messages=dropped,
            truncated_messages=truncated,
        )
        return messages

    @property
    def stats(self) -> ContextStats:
        """最近一次 build() 的统计；未 build 过则返回空统计。"""
        return getattr(self, "_last_stats", ContextStats())
