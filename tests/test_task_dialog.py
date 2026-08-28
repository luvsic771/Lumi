"""任务对话框测试：关联目标下拉（V2.1）。"""
import os
from types import SimpleNamespace

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtWidgets import QApplication

from gui.task_dialog import TaskDialog


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


class FakeGoal:
    def __init__(self, gid: int, name: str, gtype: str = "week"):
        self.id = gid
        self.name = name
        self.type = gtype


class FakeGoalManager:
    def __init__(self, goals=None):
        self._goals = goals or []

    def list(self):
        return self._goals


def test_goal_combo_lists_goals(qt_app):
    """新建任务：关联目标下拉列出目标，选择后 get_data 返回 goal_id。"""
    gm = FakeGoalManager([
        FakeGoal(1, "完成 Lumi V2", "week"),
        FakeGoal(2, "学习计划", "month"),
    ])
    dlg = TaskDialog(goal_manager=gm)
    assert dlg.goal_combo.itemText(0) == "不关联"
    assert dlg.goal_combo.itemData(0) is None
    texts = [dlg.goal_combo.itemText(i) for i in range(dlg.goal_combo.count())]
    assert any("完成 Lumi V2" in t for t in texts)
    assert any("学习计划" in t for t in texts)
    # 选中第一个目标
    dlg.goal_combo.setCurrentIndex(1)
    assert dlg.get_data()["goal_id"] == 1
    dlg.close()


def test_goal_combo_no_manager(qt_app):
    """无 GoalManager（旧调用）时下拉只有"不关联"，不崩溃。"""
    dlg = TaskDialog()
    assert dlg.goal_combo.count() == 1
    assert dlg.get_data()["goal_id"] is None
    dlg.close()


def test_goal_combo_load_existing(qt_app):
    """编辑已有任务：回填已关联目标。"""
    gm = FakeGoalManager([FakeGoal(5, "目标A", "year")])
    task = SimpleNamespace(
        title="旧任务", content="", category="学习", priority=2,
        due_at=None, remind_at=None, goal_id=5,
    )
    dlg = TaskDialog(task=task, goal_manager=gm)
    assert dlg.goal_combo.currentData() == 5
    # 改选"不关联"则清空 goal_id
    dlg.goal_combo.setCurrentIndex(0)
    assert dlg.get_data()["goal_id"] is None
    dlg.close()
