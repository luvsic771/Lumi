"""意图解析：自然语言 -> 结构化 IntentResult。

策略（分级降级）：
1. 本地兜底：core/time_parser.extract_reminder 解析出"时间+内容"即建任务意图
   （无需 API Key，离线可用）；
2. LLM 增强：本地未命中且已配置 API Key 时，用 chat_json 解析完整意图
   （分类/优先级/截止/计划）；
3. 均未命中 -> 普通聊天意图 action="chat"。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ai.llm_client import LLMClient, LLMError
from ai.prompt import build_intent_messages
from core.time_parser import extract_reminder

# 时间字段可接受的格式
_DATETIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S")


@dataclass
class IntentResult:
    """结构化的用户意图。"""

    action: str = "chat"                 # create_task / plan / chat
    task: str | None = None              # 任务标题
    content: str | None = None           # 任务内容
    category: str | None = None          # 分类
    priority: int | None = None          # 1高 2中 3低
    due_at: datetime | None = None       # 截止时间
    remind_at: datetime | None = None    # 提醒时间
    plan: list[str] | None = None        # 计划步骤
    source: str = "local"                # local / llm

    @property
    def should_create_task(self) -> bool:
        """是否应创建任务。"""
        return self.action == "create_task" and bool(self.task)


class IntentParser:
    """意图解析器。"""

    def __init__(self, llm: LLMClient | None = None) -> None:
        self.llm = llm

    def parse(self, text: str, now: datetime | None = None) -> IntentResult:
        """解析用户输入。"""
        if not text or not text.strip():
            return IntentResult(action="chat")

        # 1. 本地兜底
        local = self._parse_local(text, now)
        if local is not None:
            return local

        # 2. LLM 增强
        if self.llm is not None and self.llm.is_configured():
            try:
                data = self.llm.chat_json(build_intent_messages(text))
                result = self._from_llm(data)
                if result.action != "chat":
                    return result
            except (LLMError, ValueError, KeyError, json.JSONDecodeError):
                pass  # 降级为普通聊天

        return IntentResult(action="chat")

    # ---- 本地兜底 ----
    def _parse_local(self, text: str, now: datetime | None) -> IntentResult | None:
        info = extract_reminder(text, now)
        if info is not None and info.content:
            return IntentResult(
                action="create_task",
                task=info.content,
                remind_at=info.remind_at,
                source="local",
            )
        return None

    # ---- LLM 解析 ----
    def _from_llm(self, data: dict[str, Any]) -> IntentResult:
        action = str(data.get("action") or "chat")
        if action == "create_task":
            task = (data.get("task") or "").strip()
            if not task:
                return IntentResult(action="chat")
            return IntentResult(
                action="create_task",
                task=task,
                content=_clean_str(data.get("content")),
                category=_clean_str(data.get("category")),
                priority=_to_priority(data.get("priority")),
                due_at=_parse_dt(data.get("due_at")),
                remind_at=_parse_dt(data.get("remind_at")),
                source="llm",
            )
        if action == "plan":
            plan = data.get("plan")
            plan_list = [str(p).strip() for p in plan if str(p).strip()] if isinstance(plan, list) else None
            return IntentResult(
                action="plan",
                task=_clean_str(data.get("task")) or None,
                plan=plan_list,
                source="llm",
            )
        return IntentResult(action="chat")


def _clean_str(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _to_priority(value: Any) -> int | None:
    try:
        priority = int(value)
        return priority if priority in (1, 2, 3) else None
    except (TypeError, ValueError):
        return None


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    for fmt in _DATETIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None
