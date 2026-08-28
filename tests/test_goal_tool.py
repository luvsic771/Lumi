"""目标（Goal）Agent 工具单元测试。

使用实现 GoalManager 契约方法的最小 stub，不依赖 core.goal_manager 是否已落地。
"""
from dataclasses import dataclass
from datetime import datetime

import pytest

from tools.base import BaseTool
from tools.goal_tool import (
    CreateGoalTool,
    DeleteGoalTool,
    GetGoalsTool,
    UpdateGoalProgressTool,
    UpdateGoalTool,
    build_goal_tools,
)


@dataclass
class FakeGoal:
    """用作最小 stub 返回的目标对象。"""

    id: int
    name: str
    description: str = ""
    type: str = "week"
    start_at: datetime | None = None
    deadline: datetime | None = None
    progress: int = 0
    status: str = "未开始"
    notes: str = ""
    parent_goal_id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class FakeGoalManager:
    """实现 GoalManager 契约方法的最小 stub。"""

    def __init__(self) -> None:
        self._seq = 0
        self._goals: dict[int, FakeGoal] = {}

    def create(self, name, description="", type="week", start_at=None,
               deadline=None, parent_goal_id=None) -> FakeGoal:
        self._seq += 1
        goal = FakeGoal(
            id=self._seq, name=name, description=description, type=type,
            start_at=start_at, deadline=deadline, parent_goal_id=parent_goal_id,
            created_at=datetime.now(), updated_at=datetime.now(),
        )
        self._goals[goal.id] = goal
        return goal

    def get(self, goal_id):
        return self._goals.get(goal_id)

    def list(self, status=None, type=None, parent_goal_id=None):
        result = []
        for g in self._goals.values():
            if status is not None and g.status != status:
                continue
            if type is not None and g.type != type:
                continue
            if parent_goal_id is not None and g.parent_goal_id != parent_goal_id:
                continue
            result.append(g)
        return result

    def update(self, goal_id, **fields):
        goal = self._goals[goal_id]
        for key, value in fields.items():
            setattr(goal, key, value)
        goal.updated_at = datetime.now()
        return goal

    def set_progress(self, goal_id, progress):
        goal = self._goals[goal_id]
        goal.progress = max(0, min(100, int(progress)))
        if goal.progress == 100:
            goal.status = "已完成"
        return goal

    def set_status(self, goal_id, status):
        goal = self._goals[goal_id]
        goal.status = status
        return goal

    def delete(self, goal_id):
        self._goals.pop(goal_id, None)

    def children(self, goal_id):
        return [g for g in self._goals.values() if g.parent_goal_id == goal_id]

    def tree(self):
        result: dict[FakeGoal, list[FakeGoal]] = {}
        for g in self._goals.values():
            if g.parent_goal_id is None:
                result[g] = self.children(g.id)
        return result


@pytest.fixture()
def manager():
    return FakeGoalManager()


# ---------- 构建 ----------
def test_build_goal_tools(manager):
    tools = build_goal_tools(manager)
    assert len(tools) == 5
    assert all(isinstance(t, BaseTool) for t in tools)
    assert [t.name for t in tools] == [
        "create_goal", "update_goal", "delete_goal", "get_goals",
        "update_goal_progress",
    ]


# ---------- create_goal ----------
def test_create_goal(manager):
    result = CreateGoalTool(manager).run(
        name="读一年书", type="year", description="读书计划", deadline="2025-12-31"
    )
    assert result.ok
    assert result.data["name"] == "读一年书"
    assert result.data["progress"] == 0
    assert result.data["status"] == "未开始"
    goal = manager.get(result.data["goal_id"])
    assert goal.type == "year"


def test_create_goal_default_type(manager):
    result = CreateGoalTool(manager).run(name="默认周目标")
    assert result.ok
    assert result.data["status"] == "未开始"


def test_create_goal_missing_name(manager):
    result = CreateGoalTool(manager).run(name="  ")
    assert result.ok is False


def test_create_goal_bad_type(manager):
    result = CreateGoalTool(manager).run(name="目标", type="decade")
    assert result.ok is False


def test_create_goal_bad_deadline(manager):
    result = CreateGoalTool(manager).run(name="目标", deadline="不是日期")
    assert result.ok is False


# ---------- update_goal ----------
def test_update_goal_fields(manager):
    goal = manager.create(name="目标", type="week")
    result = UpdateGoalTool(manager).run(
        goal_id=goal.id, name="新名", status="进行中", notes="备注"
    )
    assert result.ok
    assert result.data["status"] == "进行中"
    assert manager.get(goal.id).name == "新名"


def test_update_goal_progress_auto_complete(manager):
    goal = manager.create(name="目标")
    result = UpdateGoalTool(manager).run(goal_id=goal.id, progress=100)
    assert result.ok
    assert result.data["progress"] == 100
    assert result.data["status"] == "已完成"


def test_update_goal_default_status_kept(manager):
    goal = manager.create(name="目标")
    result = UpdateGoalTool(manager).run(goal_id=goal.id, description="描述")
    assert result.ok
    assert result.data["status"] == "未开始"


def test_update_goal_missing_goal(manager):
    result = UpdateGoalTool(manager).run(goal_id=9999, name="x")
    assert result.ok is False


def test_update_goal_bad_progress(manager):
    goal = manager.create(name="目标")
    result = UpdateGoalTool(manager).run(goal_id=goal.id, progress=150)
    assert result.ok is False


def test_update_goal_bad_status(manager):
    goal = manager.create(name="目标")
    result = UpdateGoalTool(manager).run(goal_id=goal.id, status="未知")
    assert result.ok is False


# ---------- delete_goal ----------
def test_delete_goal(manager):
    goal = manager.create(name="目标")
    result = DeleteGoalTool(manager).run(goal_id=goal.id)
    assert result.ok
    assert result.data["goal_id"] == goal.id
    assert manager.get(goal.id) is None


def test_delete_goal_missing(manager):
    result = DeleteGoalTool(manager).run(goal_id=9999)
    assert result.ok is False


# ---------- get_goals ----------
def test_get_goals_filter(manager):
    manager.create(name="年目标", type="year")
    manager.create(name="月目标", type="month")
    manager.create(name="周目标", type="week")
    result = GetGoalsTool(manager).run(type="year")
    assert result.ok
    assert len(result.data["goals"]) == 1
    assert result.data["goals"][0]["type"] == "year"
    assert set(result.data["goals"][0]) == {"id", "name", "type", "progress", "status"}


def test_get_goals_bad_type(manager):
    result = GetGoalsTool(manager).run(type="decade")
    assert result.ok is False


def test_get_goals_bad_status(manager):
    result = GetGoalsTool(manager).run(status="未知")
    assert result.ok is False


# ---------- update_goal_progress ----------
def test_update_goal_progress(manager):
    goal = manager.create(name="目标")
    result = UpdateGoalProgressTool(manager).run(goal_id=goal.id, progress=100)
    assert result.ok
    assert result.data["progress"] == 100
    assert result.data["status"] == "已完成"


def test_update_goal_progress_invalid(manager):
    goal = manager.create(name="目标")
    too_high = UpdateGoalProgressTool(manager).run(goal_id=goal.id, progress=101)
    assert too_high.ok is False
    assert UpdateGoalProgressTool(manager).run(goal_id=goal.id, progress=-1).ok is False
    assert UpdateGoalProgressTool(manager).run(goal_id=goal.id).ok is False


def test_update_goal_progress_missing_goal(manager):
    result = UpdateGoalProgressTool(manager).run(goal_id=9999, progress=50)
    assert result.ok is False
