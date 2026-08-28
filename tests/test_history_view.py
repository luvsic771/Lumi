"""历史视图测试（offscreen 平台，用最小假 TaskManager，不依赖真实 DB）。

覆盖：日期列表、按日查看、编辑持久化（不跨日污染）、新增带 date、
删除联动。编辑/新增对话框用 monkeypatch 替换为假对话框，避免 exec 阻塞。
"""
import os
from datetime import datetime

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gui.history_view import HistoryView

TODAY = "2026-06-01"
OTHER_DAY = "2026-05-30"


class FakeTask:
    _seq = 0

    def __init__(self, title: str, date: str = TODAY, status: str = "pending") -> None:
        FakeTask._seq += 1
        self.id = FakeTask._seq
        self.title = title
        self.date = date
        self.status = status
        self.category = "默认"
        self.priority = 2
        self.tags = ""
        self.content = ""
        self.due_at = None
        self.remind_at = None
        self.created_at = datetime.now()


class FakeTaskManager:
    def __init__(self, tasks: list | None = None) -> None:
        self._tasks = tasks or []
        self._store = {t.id: t for t in self._tasks}
        self._seq = max(self._store) if self._store else 0
        self._create_calls: list[tuple[list[str], str]] = []

    def list_history_dates(self, limit: int = 30) -> list[str]:
        dates = sorted({t.date for t in self._store.values()}, reverse=True)
        return dates[:limit]

    def list_by_date(self, date: str) -> list:
        return [t for t in self._store.values() if t.date == date]

    def get(self, task_id: int):
        return self._store.get(task_id)

    def create(self, title: str, content: str = "", category: str = "默认",
               priority: int = 2, due_at=None, remind_at=None, date: str = TODAY,
               tags: str = "", goal_id=None):
        self._seq += 1
        t = FakeTask(title, date=date)
        t.category = category
        t.content = content
        t.priority = priority
        t.tags = tags
        self._store[t.id] = t
        self._create_calls.append(([title], date))
        return t

    def update(self, task_id: int, **fields) -> FakeTask:
        t = self._store[task_id]
        for k, v in fields.items():
            if k in ("title", "content", "category", "priority", "status",
                     "due_at", "remind_at"):
                setattr(t, k, v)
        return t

    def complete(self, task_id: int):
        self._store[task_id].status = "completed"
        return self._store[task_id]

    def reopen(self, task_id: int):
        self._store[task_id].status = "pending"
        return self._store[task_id]

    def delete(self, task_id: int) -> None:
        self._store.pop(task_id, None)


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


def _task_list(view: HistoryView) -> list:
    return [
        view.task_list.itemWidget(view.task_list.item(i))
        for i in range(view.task_list.count())
    ]


def test_dates_listed(qt_app):
    """日期列表按倒序显示有任务的日期。"""
    tm = FakeTaskManager([FakeTask("A", TODAY), FakeTask("B", OTHER_DAY)])
    view = HistoryView(tm)
    assert view.date_list.count() == 2
    assert view.date_list.item(0).text() == TODAY
    assert view.date_list.item(1).text() == OTHER_DAY
    view.deleteLater()


def test_select_date_loads_only_that_day(qt_app):
    """选择日期只加载该日任务（不跨日污染）。"""
    a = FakeTask("A", TODAY)
    b = FakeTask("B", OTHER_DAY)
    view = HistoryView(FakeTaskManager([a, b]))
    item = view.date_list.findItems(TODAY, Qt.MatchFlag.MatchExactly)[0]
    view.date_list.setCurrentItem(item)
    assert view.task_list.count() == 1
    row = view.task_list.itemWidget(view.task_list.item(0))
    assert row.title_label.text() == "A"
    view.deleteLater()


def test_edit_persist_and_keeps_date(qt_app, monkeypatch):
    """编辑持久化，且不改变归属日期。"""
    a = FakeTask("旧任务", TODAY)
    view = HistoryView(FakeTaskManager([a]))
    view.current_date = TODAY
    view.reload_tasks()

    class FakeDialog:
        def __init__(self, *a, **k):
            pass

        def exec(self):
            return True

        def get_data(self):
            return {
                "title": "改名后",
                "content": "新内容",
                "category": "工作",
                "priority": 1,
                "due_at": None,
                "remind_at": None,
            }

    monkeypatch.setattr("gui.history_view.TaskDialog", FakeDialog)
    view._edit_task(a.id)
    stored = view.manager._store[a.id]
    assert stored.title == "改名后"
    assert stored.category == "工作"
    assert stored.date == TODAY  # 仍在原日，未跨日污染
    view.deleteLater()


def test_new_task_creates_with_selected_date(qt_app, monkeypatch):
    """在选中日期下新增任务：归属该日期。"""
    a = FakeTask("已有", TODAY)
    view = HistoryView(FakeTaskManager([a]))
    view.current_date = OTHER_DAY
    view.reload_tasks()

    class FakeDialog:
        def __init__(self, *a, **k):
            pass

        def exec(self):
            return True

        def get_data(self):
            return {
                "title": "新增任务",
                "content": "",
                "category": "默认",
                "priority": 2,
                "due_at": None,
                "remind_at": None,
            }

    monkeypatch.setattr("gui.history_view.TaskDialog", FakeDialog)
    view._new_task()
    created = [t for t in view.manager._store.values() if t.title == "新增任务"]
    assert len(created) == 1
    assert created[0].date == OTHER_DAY
    view.deleteLater()


def test_delete_removes_task(qt_app):
    """删除该日任务后列表刷新。"""
    a = FakeTask("待删除", TODAY)
    b = FakeTask("保留", TODAY)
    view = HistoryView(FakeTaskManager([a, b]))
    item = view.date_list.findItems(TODAY, Qt.MatchFlag.MatchExactly)[0]
    view.date_list.setCurrentItem(item)
    assert view.task_list.count() == 2
    view._delete_task(a.id)
    assert a.id not in view.manager._store
    assert b.id in view.manager._store
    view.deleteLater()
