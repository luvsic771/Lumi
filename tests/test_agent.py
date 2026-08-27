"""Agent 核心单元测试：ReAct 循环（FakeLLM 模拟多轮工具调用）。"""
from datetime import datetime

import pytest

from ai.agent import Agent, AgentResult
from ai.llm_client import LLMNotConfiguredError
from core.database import create_db_engine, create_session_factory, init_db
from core.task_manager import TaskManager
from tools.base import ToolRegistry
from tools.task_tool import build_task_tools


class FakeLLM:
    """按序返回预设 JSON 的模拟 LLM。"""

    def __init__(self, responses, configured=True):
        self._responses = list(responses)
        self._configured = configured
        self.calls = []

    def is_configured(self) -> bool:
        return self._configured

    def chat_json(self, messages, **kwargs):
        self.calls.append(messages)
        if not self._responses:
            return {"answer": "完成"}
        return self._responses.pop(0)


@pytest.fixture()
def env(tmp_path):
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    tasks = TaskManager(factory)
    registry = ToolRegistry()
    registry.register_all(build_task_tools(tasks))
    yield registry, tasks
    engine.dispose()


def test_agent_creates_task_with_tool(env):
    """Agent 调用 create_task 工具后给出最终答复。"""
    registry, tasks = env
    llm = FakeLLM([
        {"thought": "需要建任务", "tool": "create_task",
         "args": {"title": "学习Java", "category": "学习",
                  "remind_at": "2025-03-20 20:00"}},
        {"answer": "已为你创建学习 Java 的任务，提醒时间 20:00。"},
    ])
    agent = Agent(llm, registry)

    result = agent.run("安排我未来30天Java学习计划")

    assert result.ok
    assert len(result.steps) == 1
    assert result.steps[0].tool == "create_task"
    assert "已为你创建" in result.answer
    # 验证任务真实落库
    task = tasks.list()[0]
    assert task.title == "学习Java"
    assert task.remind_at == datetime(2025, 3, 20, 20, 0)


def test_agent_multi_step(env):
    """Agent 多轮工具调用（先建任务再查列表）。"""
    registry, tasks = env
    llm = FakeLLM([
        {"thought": "先建任务", "tool": "create_task",
         "args": {"title": "写周报"}},
        {"thought": "查一下", "tool": "list_tasks", "args": {}},
        {"answer": "已创建并确认任务。"},
    ])
    agent = Agent(llm, registry)

    result = agent.run("帮我创建写周报任务并确认")

    assert result.ok
    assert len(result.steps) == 2
    assert [s.tool for s in result.steps] == ["create_task", "list_tasks"]


def test_agent_unknown_tool_feedback(env):
    """未知工具：结果反馈给 LLM 继续，不崩溃。"""
    registry, tasks = env
    llm = FakeLLM([
        {"thought": "尝试未知工具", "tool": "no_such_tool", "args": {}},
        {"answer": "该工具不可用，我换个方式。"},
    ])
    agent = Agent(llm, registry)

    result = agent.run("测试")
    assert result.ok
    assert len(result.steps) == 1
    assert "不存在" in result.steps[0].result


def test_agent_direct_answer(env):
    """LLM 直接给出答案（无需工具）。"""
    registry, _ = env
    llm = FakeLLM([{"answer": "好的，不用工具。"}])
    agent = Agent(llm, registry)
    result = agent.run("你好")
    assert result.ok
    assert result.steps == []
    assert result.answer == "好的，不用工具。"


def test_agent_not_configured(env):
    """未配置 API Key：Agent 降级提示。"""
    registry, _ = env
    llm = FakeLLM([], configured=False)
    agent = Agent(llm, registry)
    result = agent.run("安排计划")
    assert result.ok is False
    assert "API Key" in result.answer


def test_agent_max_iterations(env):
    """达到最大轮次强制结束。"""
    registry, _ = env
    llm = FakeLLM([
        {"thought": "重复", "tool": "list_tasks", "args": {}},
    ] * 20)  # 永远调用工具不给出答案
    agent = Agent(llm, registry, max_iterations=3)
    result = agent.run("循环测试")
    assert result.ok is False
    assert "最大执行轮次" in result.answer
    assert len(result.steps) == 3


def test_agent_llm_error(env):
    """LLM 调用失败：返回错误信息。"""
    registry, _ = env

    class ErrorLLM:
        def is_configured(self):
            return True

        def chat_json(self, messages, **kwargs):
            raise LLMNotConfiguredError("boom")

    agent = Agent(ErrorLLM(), registry)
    result = agent.run("测试")
    assert result.ok is False
    assert "中断" in result.answer
