"""跨天 / 顺延（Day）Agent 工具单元测试。

使用实现 DayManager / TaskManager 契约方法的最小 stub，
不依赖 core.day_manager 与 TaskManager 扩展方法是否已落地。
"""
from dataclasses import dataclass
from datetime import datetime

import pytest

from tools.base import BaseTool
from tools.day_tool import (
    CarryForwardTaskTool,
    GetHistoryTool,
    GetTasksByDateTool,
    GetTodayTasksTool,
    build_day_tools,
)

TODAY = "2025-06-01"


@dataclass
class FakeTask:
    """用作最小 stub 返回的任务对象。"""

    id: int
    title: str
    status: str = "pending"
    category: str = "默认"
    priority: int = 2
    date: str = TODAY
    due_at: datetime | None = None
    remind_at: datetime | None = None


class FakeTaskManager:
    """实现 TaskManager 契约扩展方法的最小 stub。"""

    def __init__(self) -> None:
        self._seq = 0
        self._tasks: list[FakeTask] = []

    def _add(self, title: str, date: str = TODAY, status: str = "pending") -> FakeTask:
        self._seq += 1
        task = FakeTask(id=self._seq, title=title, date=date, status=status)
        self._tasks.append(task)
        return task

    def list_today(self):
        return [t for t in self._tasks if t.date == TODAY]

    def list_by_date(self, date):
        return [t for t in self._tasks if t.date == date]

    def list_history_dates(self, limit: int = 30):
        dates = sorted({t.date for t in self._tasks if t.date != TODAY}, reverse=True)
        return dates if len(dates) <= limit else dates[:limit]


class FakeDayManager:
    """实现 DayManager 契约方法的最小 stub。"""

    def __init__(self, tasks: FakeTaskManager) -> None:
        self.tasks = tasks

    def today(self):
        return TODAY

    def carry_forward(self, task_id):
        source = next((t for t in self.tasks._tasks if t.id == task_id), None)
        if source is None:
            raise ValueError(f"任务不存在: id={task_id}")
        new_task = self.tasks._add(source.title, date=TODAY, status="pending")
        return new_task


@pytest.fixture()
def env():
    tasks = FakeTaskManager()
    tasks._add("今天的事", date=TODAY)
    tasks._add("已完成的事", date=TODAY, status="completed")
    tasks._add("昨天的活", date="2025-05-31")
    tasks._add("前天的活", date="2025-05-30")
    day = FakeDayManager(tasks)
    return day, tasks


# ---------- 构建 ----------
def test_build_day_tools(env):
    day, tasks = env
    tools = build_day_tools(day, tasks)
    assert len(tools) == 4
    assert all(isinstance(t, BaseTool) for t in tools)
    assert [t.name for t in tools] == [
        "get_today_tasks", "get_tasks_by_date", "get_history", "carry_forward_task",
    ]


# ---------- get_today_tasks ----------
def test_get_today_tasks(env):
    day, tasks = env
    result = GetTodayTasksTool(day, tasks).run()
    assert result.ok
    assert result.data["date"] == TODAY
    assert result.data["total"] == 2
    assert result.data["completed"] == 1
    titles = {t["title"] for t in result.data["tasks"]}
    assert titles == {"今天的事", "已完成的事"}
    assert set(result.data["tasks"][0]) >= {"id", "title", "status", "date"}


# ---------- get_tasks_by_date ----------
def test_get_tasks_by_date(env):
    day, tasks = env
    result = GetTasksByDateTool(day, tasks).run(date="2025-05-31")
    assert result.ok
    assert result.data["date"] == "2025-05-31"
    assert len(result.data["tasks"]) == 1
    assert result.data["tasks"][0]["title"] == "昨天的活"


def test_get_tasks_by_date_bad_date(env):
    day, tasks = env
    result = GetTasksByDateTool(day, tasks).run(date="2025/05/31")
    assert result.ok is False


def test_get_tasks_by_date_missing_date(env):
    day, tasks = env
    result = GetTasksByDateTool(day, tasks).run()
    assert result.ok is False


# ---------- get_history ----------
def test_get_history(env):
    day, tasks = env
    result = GetHistoryTool(day, tasks).run()
    assert result.ok
    assert result.data["dates"] == ["2025-05-31", "2025-05-30"]
    assert result.data["total"] == 2


def test_get_history_limit(env):
    day, tasks = env
    result = GetHistoryTool(day, tasks).run(limit=1)
    assert result.ok
    assert result.data["dates"] == ["2025-05-31"]
    assert result.data["total"] == 1


def test_get_history_bad_limit(env):
    day, tasks = env
    assert GetHistoryTool(day, tasks).run(limit=0).ok is False
    assert GetHistoryTool(day, tasks).run(limit="x").ok is False


# ---------- carry_forward_task ----------
def test_carry_forward_task(env):
    day, tasks = env
    # 顺延昨天的任务
    result = CarryForwardTaskTool(day, tasks).run(task_id=3)
    assert result.ok
    assert result.data["new_task_id"] == 5
    assert result.data["title"] == "昨天的活"
    assert result.data["date"] == TODAY
    # 原任务保留
    assert len([t for t in tasks._tasks if t.title == "昨天的活"]) == 2


def test_carry_forward_task_missing_id(env):
    day, tasks = env
    result = CarryForwardTaskTool(day, tasks).run(task_id=9999)
    assert result.ok is False


def test_carry_forward_task_bad_id(env):
    day, tasks = env
    result = CarryForwardTaskTool(day, tasks).run(task_id="xyz")
    assert result.ok is False
