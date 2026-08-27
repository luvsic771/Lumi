"""AI 聊天窗口冒烟测试（offscreen 平台）。

用 FakeLLM 避免真实网络调用；验证消息渲染、意图联动建任务、
工作线程成功/失败路径。
"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtWidgets import QApplication

from ai.intent_parser import IntentParser
from ai.llm_client import LLMClient, LLMNotConfiguredError
from core.config import AIConfig
from core.database import create_db_engine, create_session_factory, init_db
from core.task_manager import TaskManager
from gui.chat_view import ChatView


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


class FakeLLM:
    """本地模拟 LLM 客户端（同时支持 chat 与 chat_json）。"""

    def __init__(self, reply="好的，已收到！", configured=True, error=None,
                 json_responses=None):
        self._reply = reply
        self._configured = configured
        self._error = error
        self._json_responses = list(json_responses or [])
        self.calls = []

    def is_configured(self) -> bool:
        return self._configured

    def chat(self, messages):
        self.calls.append(messages)
        if self._error:
            raise self._error
        return self._reply

    def chat_json(self, messages, **kwargs):
        self.calls.append(messages)
        if self._error:
            raise self._error
        if self._json_responses:
            return self._json_responses.pop(0)
        return {"answer": "完成"}


def _make_view(tmp_path, llm=None) -> tuple[ChatView, TaskManager]:
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    tasks = TaskManager(factory)
    if llm is None:
        llm = FakeLLM()
    view = ChatView(llm, IntentParser(llm=None), tasks)
    return view, tasks


def test_view_constructs(qt_app, tmp_path):
    """构造成功：欢迎消息存在，发送按钮可用。"""
    view, _ = _make_view(tmp_path)
    assert view.message_list.count() == 1  # 欢迎语
    assert view.send_btn.isEnabled()
    view.deleteLater()


def test_send_renders_user_and_ai_messages(qt_app, tmp_path):
    """发送后用户气泡 + AI 回复出现（同步等待 worker）。"""
    llm = FakeLLM(reply="你好！")
    view, _ = _make_view(tmp_path, llm)
    view.input_edit.setPlainText("你好")
    view._send()
    # 等待工作线程结束
    view._worker.wait(3000)
    QApplication.processEvents()
    assert view.message_list.count() == 3  # 欢迎 + 用户 + 助手
    assert llm.calls and "你好" in llm.calls[0][-1]["content"]
    assert view.send_btn.isEnabled()  # 恢复可用
    view.deleteLater()


def test_send_creates_task_from_intent(qt_app, tmp_path):
    """自然语言建任务联动：命中意图自动创建任务。"""
    llm = FakeLLM(reply="好的，已创建任务。")
    view, tasks = _make_view(tmp_path, llm)
    view.input_edit.setPlainText("下午3点提醒我学习Redis")
    view._send()
    view._worker.wait(3000)
    QApplication.processEvents()

    task = tasks.list()[0]
    assert task.title == "学习Redis"
    assert task.remind_at is not None
    # AI 回复附带了任务确认
    view.deleteLater()


def test_send_not_configured_shows_hint(qt_app, tmp_path):
    """未配置 API Key：LLM 报错并显示提示，不崩溃。"""
    llm = FakeLLM(error=LLMNotConfiguredError("未配置 API Key"))
    view, _ = _make_view(tmp_path, llm)
    view.input_edit.setPlainText("你好")
    view._send()
    view._worker.wait(3000)
    QApplication.processEvents()
    assert view.message_list.count() >= 2  # 用户消息 + 错误提示
    view.deleteLater()


def test_send_generic_error_shows_hint(qt_app, tmp_path):
    """LLM 通用错误显示提示，不崩溃。"""
    llm = FakeLLM(error=RuntimeError("网络超时"))
    view, _ = _make_view(tmp_path, llm)
    view.input_edit.setPlainText("你好")
    view._send()
    view._worker.wait(3000)
    QApplication.processEvents()
    assert view.message_list.count() >= 2
    view.deleteLater()


def test_empty_input_ignored(qt_app, tmp_path):
    """空输入不发送。"""
    view, _ = _make_view(tmp_path)
    view.input_edit.setPlainText("   ")
    view._send()
    assert view.message_list.count() == 1
    view.deleteLater()


def test_busy_state_blocks_double_send(qt_app, tmp_path):
    """发送中禁用输入与按钮（防重复提交）。"""
    view, _ = _make_view(tmp_path)
    view.input_edit.setPlainText("你好")
    view._send()
    assert not view.send_btn.isEnabled()
    assert not view.input_edit.isEnabled()
    view._worker.wait(3000)
    view.deleteLater()


def test_agent_mode_creates_task_via_tools(qt_app, tmp_path):
    """Agent 模式：规划→调用 create_task 工具→任务落库并显示步骤。"""
    from ai.agent import Agent
    from core.database import create_db_engine, create_session_factory, init_db
    from tools.base import ToolRegistry
    from tools.task_tool import build_task_tools

    engine = create_db_engine(tmp_path / "agent.db")
    init_db(engine)
    factory = create_session_factory(engine)
    tasks = TaskManager(factory)

    llm = FakeLLM(json_responses=[
        {"thought": "先建任务", "tool": "create_task",
         "args": {"title": "30天Java计划", "category": "学习"}},
        {"answer": "已创建 Java 学习任务。"},
    ])
    registry = ToolRegistry()
    registry.register_all(build_task_tools(tasks))
    agent = Agent(llm, registry)

    view = ChatView(llm, IntentParser(llm=None), tasks, agent=agent)
    view.agent_check.setChecked(True)
    view.input_edit.setPlainText("安排我未来30天Java学习计划")
    view._send()
    view._worker.wait(3000)
    QApplication.processEvents()

    assert tasks.list()[0].title == "30天Java计划"
    assert view.message_list.count() >= 3  # 欢迎 + 用户 + Agent 结果
    view.deleteLater()
