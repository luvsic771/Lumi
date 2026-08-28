"""任务视图冒烟测试（offscreen 平台）。

覆盖：任务行展示、完成勾选状态流转、筛选联动。
"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from core.database import create_db_engine, create_session_factory, init_db
from core.task_manager import TaskManager
from gui.task_view import STATUS_FILTERS, TaskListItem, TaskView


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


def _make_view(tmp_path) -> tuple[TaskView, TaskManager]:
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    manager = TaskManager(factory)
    return TaskView(manager), manager


def test_view_constructs_empty(qt_app, tmp_path):
    """空库构造：列表隐藏，提示可见。"""
    view, _ = _make_view(tmp_path)
    assert view.list_widget.isHidden()
    assert not view.empty_label.isHidden()
    view.deleteLater()


def test_list_renders_tasks(qt_app, tmp_path):
    """任务渲染到列表，行内标题正确。"""
    view, manager = _make_view(tmp_path)
    task = manager.create(title="学习 Redis", category="学习", priority=1)
    view.reload()
    assert view.list_widget.count() == 1
    item = view.list_widget.item(0)
    row = view.list_widget.itemWidget(item)
    assert isinstance(row, TaskListItem)
    assert row.title_label.text() == "学习 Redis"
    assert "[高]" in row.meta_label.text()
    view.deleteLater()


def test_complete_toggle_flows_to_db(qt_app, tmp_path):
    """勾选完成 → 数据库状态流转。"""
    view, manager = _make_view(tmp_path)
    task = manager.create(title="待完成")
    view.reload()
    row = view.list_widget.itemWidget(view.list_widget.item(0))
    row.checkbox.setChecked(True)
    assert manager.get(task.id).status.value == "completed"
    # 状态筛选到"已完成"后列表只显示它
    view.status_combo.setCurrentIndex(3)  # 已完成
    assert view.list_widget.count() == 1
    view.deleteLater()


def test_status_filter(qt_app, tmp_path):
    """状态筛选联动列表。"""
    view, manager = _make_view(tmp_path)
    manager.create(title="待办任务")
    done = manager.create(title="已完成任务")
    manager.complete(done.id)
    view.reload()
    assert view.list_widget.count() == 2

    view.status_combo.setCurrentIndex(3)  # 已完成
    assert view.list_widget.count() == 1
    row = view.list_widget.itemWidget(view.list_widget.item(0))
    assert row.title_label.text() == "已完成任务"
    view.deleteLater()


def test_search_keyword(qt_app, tmp_path):
    """关键词搜索联动列表。"""
    view, manager = _make_view(tmp_path)
    manager.create(title="学习 Redis")
    manager.create(title="健身打卡")
    view.reload()
    view.search_edit.setText("Redis")
    assert view.list_widget.count() == 1
    view.deleteLater()


def test_category_filter(qt_app, tmp_path):
    """分类筛选联动列表。"""
    view, manager = _make_view(tmp_path)
    manager.create(title="学习任务", category="学习")
    manager.create(title="工作汇报", category="工作")
    view.reload()
    idx = view.category_combo.findText("学习")
    view.category_combo.setCurrentIndex(idx)
    assert view.list_widget.count() == 1
    view.deleteLater()


def test_delete_button_removes_task(qt_app, tmp_path):
    """删除按钮从数据库移除任务。"""
    view, manager = _make_view(tmp_path)
    task = manager.create(title="待删除")
    view.reload()
    row = view.list_widget.itemWidget(view.list_widget.item(0))
    row.delete_requested.emit(task.id)  # 模拟点击删除
    assert manager.get(task.id) is None
    view.deleteLater()


# ============ V2：标签显示 / 标签筛选（用假 manager，不依赖真实 DB） ============
class FakeTagTask:
    _seq = 0

    def __init__(self, title: str, tags: str = "") -> None:
        FakeTagTask._seq += 1
        self.id = FakeTagTask._seq
        self.title = title
        self.tags = tags
        self.category = "默认"
        self.priority = 2
        self.status = "pending"
        self.content = ""
        self.due_at = None


class FakeTagManager:
    """仅实现标签测试所需的最小接口。"""

    def __init__(self, tasks: list) -> None:
        self._tasks = tasks

    def list(self, status=None, category=None, keyword=None, date=None,
             tags=None, goal_id=None):
        out = list(self._tasks)
        if status:
            out = [t for t in out if t.status == status]
        if tags:
            tset = set(tags.split(","))
            out = [t for t in out if tset & set((t.tags or "").split(","))]
        return out

    def categories(self):
        return []


def test_tag_chip_displayed(qt_app):
    """带标签任务渲染标签徽章。"""
    from PySide6.QtWidgets import QLabel

    view = TaskView(FakeTagManager([FakeTagTask("学习任务", "学习,重要")]))
    row = view.list_widget.itemWidget(view.list_widget.item(0))
    chips = [c for c in row.findChildren(QLabel) if c.objectName() == "TagChip"]
    assert len(chips) == 1
    assert "#学习" in chips[0].text()
    assert "#重要" in chips[0].text()
    view.deleteLater()


def test_tag_filter(qt_app):
    """按标签筛选列表。"""
    view = TaskView(FakeTagManager([
        FakeTagTask("学习Redis", "学习,重要"),
        FakeTagTask("健身打卡", "健身"),
    ]))
    # 全部标签 + 学习 + 健身 + 重要
    assert view.tag_combo.count() == 4
    idx = view.tag_combo.findText("学习")
    view.tag_combo.setCurrentIndex(idx)
    assert view.list_widget.count() == 1
    row = view.list_widget.itemWidget(view.list_widget.item(0))
    assert row.title_label.text() == "学习Redis"
    view.deleteLater()


def test_refresh_button_exists(qt_app):
    """任务页提供手动刷新按钮（AI 等外部创建任务后的兜底刷新入口）。"""
    view = TaskView(FakeTagManager([]))
    assert hasattr(view, "refresh_btn")
    assert view.refresh_btn.text() == "↻ 刷新"
    calls = []
    view.reload = lambda: calls.append(True)
    view.refresh_btn.click()
    assert calls == [True]
    view.deleteLater()

