"""意图解析器单元测试：本地兜底 / LLM 增强 / 降级。"""
from datetime import datetime

import pytest

from ai.intent_parser import IntentParser
from ai.llm_client import LLMError

NOW = datetime(2025, 3, 20, 10, 0, 0)


class FakeLLM:
    """模拟 LLM 客户端（固定 JSON 响应或抛错）。"""

    def __init__(self, data=None, configured=True, raise_error=False):
        self._data = data
        self._configured = configured
        self._raise_error = raise_error

    def is_configured(self) -> bool:
        return self._configured

    def chat_json(self, messages):
        if self._raise_error:
            raise LLMError("模拟调用失败")
        return self._data


def test_local_parse_create_task():
    """本地兜底：带时间+内容的输入 -> 建任务意图（无需 LLM）。"""
    parser = IntentParser(llm=None)
    result = parser.parse("下午3点提醒我学习Redis", NOW)
    assert result.action == "create_task"
    assert result.task == "学习Redis"
    assert result.remind_at == datetime(2025, 3, 20, 15, 0)
    assert result.source == "local"
    assert result.should_create_task is True


def test_local_parse_chat_when_no_time():
    """本地兜底：无时间信息 -> 聊天意图。"""
    parser = IntentParser(llm=None)
    result = parser.parse("你好，介绍一下你自己", NOW)
    assert result.action == "chat"
    assert result.should_create_task is False


def test_llm_parse_create_task():
    """LLM 增强：完整解析分类/优先级/时间（输入无时间词，本地不兜底）。"""
    llm = FakeLLM(data={
        "action": "create_task",
        "task": "学习SpringBoot",
        "content": "看入门教程",
        "category": "学习",
        "priority": 2,
        "due_at": "2025-03-21 18:00",
        "remind_at": "2025-03-20 20:00",
    })
    parser = IntentParser(llm=llm)
    result = parser.parse("帮我创建学习任务：学习SpringBoot，分类学习", NOW)
    assert result.action == "create_task"
    assert result.task == "学习SpringBoot"
    assert result.category == "学习"
    assert result.priority == 2
    assert result.due_at == datetime(2025, 3, 21, 18, 0)
    assert result.remind_at == datetime(2025, 3, 20, 20, 0)
    assert result.source == "llm"


def test_llm_parse_plan():
    """LLM 增强：计划意图。"""
    llm = FakeLLM(data={
        "action": "plan",
        "task": "30天学习Java",
        "plan": ["第1周基础", "第2周框架", "第3周项目"],
    })
    parser = IntentParser(llm=llm)
    result = parser.parse("帮我安排30天Java学习计划", NOW)
    assert result.action == "plan"
    assert result.plan == ["第1周基础", "第2周框架", "第3周项目"]


def test_llm_empty_task_falls_back_to_chat():
    """LLM 返回 create_task 但 task 为空 -> 聊天。"""
    llm = FakeLLM(data={"action": "create_task", "task": ""})
    parser = IntentParser(llm=llm)
    result = parser.parse("随便聊聊", NOW)
    assert result.action == "chat"


def test_llm_failure_degrades_to_chat():
    """LLM 调用失败 -> 降级为聊天（不崩溃）。"""
    llm = FakeLLM(raise_error=True)
    parser = IntentParser(llm=llm)
    result = parser.parse("帮我安排学习计划", NOW)
    assert result.action == "chat"


def test_local_takes_priority_over_llm():
    """本地兜底优先于 LLM（离线可用且结果确定）。"""
    llm = FakeLLM(data={"action": "chat"})  # 即使 LLM 说 chat
    parser = IntentParser(llm=llm)
    result = parser.parse("明天上午10点提醒我交作业", NOW)
    assert result.action == "create_task"
    assert result.source == "local"


def test_empty_input_chat():
    """空输入 -> 聊天意图。"""
    parser = IntentParser(llm=None)
    assert parser.parse("  ").action == "chat"
