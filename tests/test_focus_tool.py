"""专注（Focus）Agent 工具单元测试。

使用实现 FocusManager 契约方法的最小 stub，不依赖 core.focus_manager 是否提供
records_by_date（契约 2.4 新增）。
"""
from dataclasses import dataclass
from datetime import datetime, timedelta

import pytest

from tools.base import BaseTool
from tools.focus_tool import (
    GetFocusRecordsTool,
    TodayFocusMinutesTool,
    build_focus_tools,
)

TODAY = datetime.now().strftime("%Y-%m-%d")
YESTERDAY = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")


@dataclass
class FakeFocusRecord:
    """用作最小 stub 返回的专注记录。"""

    id: int
    start_at: datetime
    duration_min: int = 25
    finished: bool = True
    task_id: int | None = None


class FakeFocusManager:
    """实现 FocusManager 契约方法的最小 stub。"""

    def __init__(self) -> None:
        self._records: list[FakeFocusRecord] = []

    def add(self, **kwargs) -> FakeFocusRecord:
        record = FakeFocusRecord(**kwargs)
        self._records.append(record)
        return record

    def records_by_date(self, date):
        return [
            r for r in self._records
            if r.start_at.strftime("%Y-%m-%d") == date
        ]

    def history(self, limit=20):
        return self._records[:limit]

    def today_stats(self):
        finished = [r for r in self.records_by_date(TODAY) if r.finished]
        minutes = sum(r.duration_min for r in finished)
        return {"count": len(finished), "minutes": minutes}


@pytest.fixture()
def manager():
    fm = FakeFocusManager()
    # 今天：两条完成 + 一条未完成
    fm.add(
        id=1,
        start_at=datetime.now().replace(hour=9, minute=0, second=0, microsecond=0),
        duration_min=25, finished=True, task_id=10,
    )
    fm.add(
        id=2,
        start_at=datetime.now().replace(hour=10, minute=0, second=0, microsecond=0),
        duration_min=25, finished=True, task_id=11,
    )
    fm.add(
        id=3,
        start_at=datetime.now().replace(hour=11, minute=0, second=0, microsecond=0),
        duration_min=25, finished=False, task_id=None,
    )
    # 昨天：一条完成
    fm.add(
        id=4, start_at=(datetime.now() - timedelta(days=1)).replace(
            hour=9, minute=0, second=0, microsecond=0
        ),
        duration_min=50, finished=True, task_id=12,
    )
    return fm


# ---------- 构建 ----------
def test_build_focus_tools(manager):
    tools = build_focus_tools(manager)
    assert len(tools) == 2
    assert all(isinstance(t, BaseTool) for t in tools)
    assert [t.name for t in tools] == ["get_focus_records", "today_focus_minutes"]


# ---------- get_focus_records ----------
def test_get_focus_records_by_date(manager):
    result = GetFocusRecordsTool(manager).run(date=TODAY)
    assert result.ok
    assert len(result.data["records"]) == 3
    first = result.data["records"][0]
    assert set(first) == {"id", "start", "duration_min", "finished", "task_id"}
    assert first["id"] == 1
    assert first["task_id"] == 10


def test_get_focus_records_other_date(manager):
    result = GetFocusRecordsTool(manager).run(date=YESTERDAY)
    assert result.ok
    assert len(result.data["records"]) == 1
    assert result.data["records"][0]["duration_min"] == 50


def test_get_focus_records_by_date_limit(manager):
    result = GetFocusRecordsTool(manager).run(date=TODAY, limit=2)
    assert result.ok
    assert len(result.data["records"]) == 2


def test_get_focus_records_no_date_uses_history(manager):
    result = GetFocusRecordsTool(manager).run(limit=3)
    assert result.ok
    assert len(result.data["records"]) == 3


def test_get_focus_records_bad_date(manager):
    result = GetFocusRecordsTool(manager).run(date="2025/06/01")
    assert result.ok is False
    result2 = GetFocusRecordsTool(manager).run(date="   ")
    assert result2.ok is False


def test_get_focus_records_bad_limit(manager):
    result = GetFocusRecordsTool(manager).run(limit=0)
    assert result.ok is False


# ---------- today_focus_minutes ----------
def test_today_focus_minutes(manager):
    result = TodayFocusMinutesTool(manager).run()
    assert result.ok
    assert result.data["minutes"] == 50
    assert result.data["count"] == 2
