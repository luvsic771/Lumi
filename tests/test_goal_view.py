"""规划视图测试（offscreen 平台，用最小假 GoalManager，不依赖真实 DB）。

覆盖：层级渲染、进度修改、状态修改、新增（_create_goal）、删除。
对话过程通过直接驱动 GoalView 方法验证，避免 exec 阻塞。
"""
import os
from datetime import datetime

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtWidgets import QApplication

from gui.goal_view import GoalView


class FakeGoal:
    _seq = 0

    def __init__(self, name: str, gtype: str = "year", status: str = "未开始",
                 progress: int = 0, deadline=None) -> None:
        FakeGoal._seq += 1
        self.id = FakeGoal._seq
        self.name = name
        self.type = gtype
        self.status = status
        self.progress = progress
        self.deadline = deadline
        self.description = ""
        self.start_at = None
        self.parent_goal_id: int | None = None


class FakeGoalManager:
    def __init__(self, goals: list | None = None, tree: dict | None = None) -> None:
        self._goals = goals or []
        self._tree = tree if tree is not None else {}
        self._store = {g.id: g for g in self._goals}
        self._seq = max(self._store) if self._store else 0
        self._progress_calls: list[tuple[int, int]] = []
        self._status_calls: list[tuple[int, str]] = []
        self._created: list[dict] = []
        self._deleted: list[int] = []
        # 由 tree 结构自动建立父子关系（真实 Goal 带 parent_goal_id）
        for parent, children in self._tree.items():
            for c in children or []:
                c.parent_goal_id = parent.id

    def list(self, status=None, type=None, parent_goal_id=None) -> list:
        return list(self._goals)

    def tree(self) -> dict:
        return self._tree

    def get(self, goal_id: int):
        return self._store.get(goal_id)

    def create(self, name, description="", type="week", start_at=None,
               deadline=None, parent_goal_id=None) -> FakeGoal:
        self._seq += 1
        g = FakeGoal(name, gtype=type, status="未开始")
        g.description = description
        g.deadline = deadline
        g.parent_goal_id = parent_goal_id
        self._store[g.id] = g
        self._goals.append(g)
        self._created.append({"name": name, "type": type})
        return g

    def update(self, goal_id, **fields) -> FakeGoal:
        g = self._store[goal_id]
        for k, v in fields.items():
            if k in ("name", "description", "type", "start_at", "deadline",
                     "progress", "status", "notes", "parent_goal_id"):
                setattr(g, k, v)
        return g

    def set_progress(self, goal_id, progress: int) -> FakeGoal:
        self._store[goal_id].progress = progress
        self._progress_calls.append((goal_id, progress))
        return self._store[goal_id]

    def set_status(self, goal_id, status: str) -> FakeGoal:
        self._store[goal_id].status = status
        self._status_calls.append((goal_id, status))
        return self._store[goal_id]

    def delete(self, goal_id: int) -> None:
        self._deleted.append(goal_id)
        self._store.pop(goal_id, None)
        self._goals = [g for g in self._goals if g.id != goal_id]


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


def test_renders_hierarchy(qt_app):
    """层级渲染：年目标 + 子月目标均成卡片。"""
    year = FakeGoal("年度目标", gtype="year")
    month = FakeGoal("月度目标", gtype="month")
    gm = FakeGoalManager([year, month], tree={year: [month]})
    view = GoalView(gm)
    assert view.goal_cards[0].name_label.text() == "年度目标"
    assert view.goal_cards[1].name_label.text() == "月度目标"
    assert view.goal_cards[0].depth == 0
    assert view.goal_cards[1].depth == 1
    view.deleteLater()


def test_progress_change_persists(qt_app):
    """修改进度 → set_progress 被调用并更新。"""
    goal = FakeGoal("目标", gtype="year", progress=10)
    view = GoalView(FakeGoalManager([goal], tree={goal: []}))
    card = view.goal_cards[0]
    card.progress_spin.setValue(70)
    # 驱动进度提交路径
    view._on_progress(card.goal_id, 70)
    goal_id = card.goal_id
    assert view.goal_manager._progress_calls[-1] == (goal_id, 70)
    assert view.goal_manager.get(goal_id).progress == 70
    view.deleteLater()


def test_status_change_persists(qt_app):
    """修改状态 → set_status 被调用。"""
    goal = FakeGoal("目标", gtype="year", status="未开始")
    view = GoalView(FakeGoalManager([goal], tree={goal: []}))
    card = view.goal_cards[0]
    # 进行中 是第二个选项
    card.status_combo.setCurrentIndex(1)
    assert view.goal_manager._status_calls[-1] == (card.goal_id, "进行中")
    view.deleteLater()


def test_create_goal(qt_app):
    """新增目标经 _create_goal 落到 manager。"""
    view = GoalView(FakeGoalManager([], tree={}))
    view._create_goal({
        "name": "新年度目标",
        "description": "",
        "type": "year",
        "start_at": None,
        "deadline": None,
    })
    assert view.goal_manager._created[-1]["name"] == "新年度目标"
    assert view.goal_manager._created[-1]["type"] == "year"
    view.deleteLater()


def test_delete_goal(qt_app):
    """删除目标从 manager 移除。"""
    goal = FakeGoal("待删", gtype="week")
    view = GoalView(FakeGoalManager([goal], tree={goal: []}))
    view._delete_goal(goal.id)
    assert goal.id in view.goal_manager._deleted
    assert goal.id not in view.goal_manager._store
    view.deleteLater()


def test_empty_shows_hint(qt_app):
    """空列表显示提示。"""
    view = GoalView(FakeGoalManager([], tree={}))
    assert len(view.goal_cards) == 0
    view.deleteLater()
