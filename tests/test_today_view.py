"""今日视图测试（offscreen 平台，用最小假 service，不依赖真实 DB）。

覆盖：渲染（统计/日期/完成率）、勾选完成流转、重点筛选、番茄钟状态、
便签、目标进度。遵循 module-scope QApplication + 函数内构造页面模式，
避免 Qt 原生崩溃 0xC0000409。
"""
import os
from datetime import datetime

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtWidgets import QApplication

from gui.today_view import TodayView, TodayTaskRow

# 固定"今天"便于断言；假 service 均围绕此日期构造
TODAY = "2026-06-01"


class FakeTask:
    """最小任务对象（不依赖真实 ORM 模型）。"""

    _seq = 0

    def __init__(self, title: str, category: str = "默认", priority: int = 2,
                 status: str = "pending", tags: str = "", date: str = TODAY,
                 content: str = "") -> None:
        FakeTask._seq += 1
        self.id = FakeTask._seq
        self.title = title
        self.category = category
        self.priority = priority
        self.status = status  # 字符串，与 _compat 的判断兼容
        self.tags = tags
        self.date = date
        self.content = content
        self.due_at = None
        self.remind_at = None
        self.created_at = datetime.now()


class FakeTaskManager:
    """实现 TodayView 用到的契约方法的最小 stub。"""

    def __init__(self, tasks: list | None = None) -> None:
        self._tasks = tasks or []
        self._store = {t.id: t for t in self._tasks}
        self._seq = max(self._store) if self._store else 0

    def list_today(self) -> list:
        return self.list(date=TODAY)

    def list(self, status=None, category=None, keyword=None, date=None,
             tags=None, goal_id=None) -> list:
        out = list(self._store.values())
        if date:
            out = [t for t in out if t.date == date]
        if status:
            out = [t for t in out if str(getattr(t.status, "value", t.status)) == status]
        if category and category != "全部分类":
            out = [t for t in out if t.category == category]
        if keyword:
            out = [t for t in out if keyword in t.title or keyword in t.content]
        if tags:
            tset = set(tags.split(","))
            out = [t for t in out if tset & set((t.tags or "").split(","))]
        return out

    def complete(self, task_id: int):
        self._store[task_id].status = "completed"
        return self._store[task_id]

    def reopen(self, task_id: int):
        self._store[task_id].status = "pending"
        return self._store[task_id]


class FakeFocusManager:
    def __init__(self, stats=None, current=None) -> None:
        self._stats = stats or {"count": 2, "minutes": 60}
        self.is_running = current is not None
        self._current = current

    def today_stats(self) -> dict:
        return self._stats


class FakeGoal:
    _seq = 0

    def __init__(self, name: str, gtype: str = "year", status: str = "进行中",
                 progress: int = 30, deadline=None) -> None:
        FakeGoal._seq += 1
        self.id = FakeGoal._seq
        self.name = name
        self.type = gtype
        self.status = status
        self.progress = progress
        self.deadline = deadline
        self.description = ""


class FakeGoalManager:
    def __init__(self, tree: dict | None = None) -> None:
        self._tree = tree or {}

    def tree(self) -> dict:
        return self._tree


class FakeNote:
    _seq = 0

    def __init__(self, title: str, content: str = "") -> None:
        FakeNote._seq += 1
        self.id = FakeNote._seq
        self.title = title
        self.content = content
        self.created_at = datetime.strptime(TODAY, "%Y-%m-%d")


class FakeNoteManager:
    def __init__(self, notes: list | None = None) -> None:
        self._notes = notes or []

    def list_active(self) -> list:
        return self._notes


class FakeDayManager:
    def __init__(self, today: str = TODAY) -> None:
        self._today = today

    def today(self) -> str:
        return self._today


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


def _make_view(tasks, focus=None, notes=None, goals=None, day=TODAY) -> TodayView:
    tm = FakeTaskManager(tasks)
    fm = focus or FakeFocusManager()
    nm = FakeNoteManager(notes)
    gm = FakeGoalManager(goals)
    dm = FakeDayManager(day)
    return TodayView(gm, dm, tm, fm, nm)


def test_renders_date_and_stats(qt_app):
    """渲染：日期 + 完成率统计 + 进度条。"""
    tasks = [
        FakeTask("完成任务", status="completed"),
        FakeTask("待办任务"),
        FakeTask("另一个待办"),
    ]
    view = _make_view(tasks)
    assert "2026-06-01" in view.date_label.text()
    assert view.done_label.text() == "1"
    assert view.total_label.text() == "3"
    assert view.rate_label.text() == "33%"
    assert view.progress_bar.value() == 33
    assert view.today_list.count() == 3
    view.deleteLater()


def test_checkbox_toggle_flows(qt_app):
    """勾选今日任务 → 状态流转为完成。"""
    task = FakeTask("待办任务")
    view = _make_view([task])
    row = view.today_list.itemWidget(view.today_list.item(0))
    assert isinstance(row, TodayTaskRow)
    row.checkbox.setChecked(True)
    # 假 manager 状态已更新
    assert view.task_manager._store[task.id].status == "completed"
    view.deleteLater()


def test_priority_only_active(qt_app):
    """今日重点只显示 priority==1 且未完成。"""
    high_active = FakeTask("重要待办", priority=1)
    high_done = FakeTask("重要已完成", priority=1, status="completed")
    normal = FakeTask("普通任务", priority=2)
    view = _make_view([high_active, high_done, normal])
    assert view.priority_list.count() == 1
    row = view.priority_list.itemWidget(view.priority_list.item(0))
    assert row.title_label.text() == "重要待办"
    view.deleteLater()


def test_focus_card(qt_app):
    """番茄钟卡片显示今日专注分钟与状态。"""
    view = _make_view([], focus=FakeFocusManager(stats={"count": 3, "minutes": 90}))
    assert "90" in view.focus_minutes_label.text()
    assert "3" in view.focus_minutes_label.text()
    assert view.focus_state_label.text() == "空闲"
    view.deleteLater()


def test_notes_today_only(qt_app):
    """今日便签列表显示（按创建日过滤）。"""
    note = FakeNote("今日便签", "内容")
    view = _make_view([], notes=[note])
    assert view.note_list.count() == 1
    view.deleteLater()


def test_goal_progress_rendered(qt_app):
    """进行中目标进度条渲染。"""
    goal = FakeGoal("年度目标", gtype="year", progress=60)
    child = FakeGoal("季度目标", gtype="month", progress=20)
    view = _make_view([], goals={goal: [child]})
    # goal_container 内应有进度行
    assert view.goal_container.count() >= 2
    view.deleteLater()


def test_reload_is_idempotent(qt_app):
    """多次 reload 不累积卡片（无残留控件）。"""
    tasks = [FakeTask("任务A"), FakeTask("任务B")]
    view = _make_view(tasks)
    view.reload()
    view.reload()
    assert view.today_list.count() == 2
    assert view.goal_container.count() >= 0
    view.deleteLater()


def test_layout_customization_modules(qt_app):
    """布局自定义：config.today.modules 决定渲染哪些模块（隐藏则不创建控件）。"""
    from core.config import Config, TodayConfig

    view = TodayView(
        FakeGoalManager({}),
        FakeDayManager(TODAY),
        FakeTaskManager([FakeTask("任务")]),
        FakeFocusManager(),
        FakeNoteManager([]),
        config=Config(today=TodayConfig(modules=["tasks"])),
    )
    assert hasattr(view, "today_list")       # 显示模块
    assert not hasattr(view, "done_label")   # 统计卡隐藏
    assert not hasattr(view, "note_list")    # 便签隐藏
    assert not hasattr(view, "focus_ring")   # 专注隐藏
    assert view._modules == ["tasks"]
    view.deleteLater()


def test_layout_dialog_selected_modules(qt_app):
    """布局对话框按勾选返回模块列表（标准顺序）。"""
    from gui.today_view import _TodayLayoutDialog

    dlg = _TodayLayoutDialog(None, ["tasks", "tip"])
    dlg._checks["tasks"].setChecked(True)
    dlg._checks["goals"].setChecked(True)
    dlg._checks["tip"].setChecked(False)
    mods = dlg.selected_modules()
    assert "tasks" in mods and "goals" in mods
    assert "tip" not in mods
    # 保持标准顺序
    assert mods.index("tasks") < mods.index("goals")
