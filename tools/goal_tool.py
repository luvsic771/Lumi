"""目标（Goal）Agent 工具：创建 / 更新 / 删除 / 查询目标及进度。

复用 core.goal_manager.GoalManager 的契约方法（见 docs/V2_CONTRACT.md 第 2.3 节）：
create / get / list / update / set_progress / set_status / delete。
本模块只依赖工具的抽象接口（BaseTool / ToolResult），不直接 import GoalManager，
便于在 GoalManager 尚未落地时用最小 stub 独立测试。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from tools.base import BaseTool, ToolResult

# 目标类型（年 / 月 / 周）与状态（与契约 1.2 一致）
VALID_TYPES = ("year", "month", "week")
VALID_STATUSES = ("未开始", "进行中", "已完成", "已暂停", "已取消")

# create_goal 的默认目标类型
DEFAULT_TYPE = "week"


def _parse_datetime(value: Any) -> datetime | None:
    """解析工具入参中的时间（ISO 或 YYYY-MM-DD HH:MM / YYYY-MM-DD）。"""
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _to_int(value: Any) -> int | None:
    """将入参安全转为 int；失败或缺失返回 None。"""
    if value is None:
        return None
    text = str(value).strip()
    if text == "":
        return None
    try:
        return int(text)
    except ValueError:
        return None


class CreateGoalTool(BaseTool):
    """创建目标（年/月/周层级）。"""

    name = "create_goal"
    description = (
        "创建一条目标，类型为 year/month/week，可指定描述、截止时间与父目标"
    )
    parameters = {
        "name": {"type": "string", "description": "目标名", "required": True},
        "description": {"type": "string", "description": "目标描述"},
        "type": {"type": "string", "description": "目标类型 year/month/week，默认 week"},
        "deadline": {"type": "string", "description": "截止时间 YYYY-MM-DD"},
        "parent_goal_id": {"type": "integer", "description": "父目标 id（年→月→周层级）"},
    }

    def __init__(self, goal_manager: Any) -> None:
        self.goal_manager = goal_manager

    def run(self, **kwargs: Any) -> ToolResult:
        name = str(kwargs.get("name", "")).strip()
        if not name:
            return ToolResult.failure("目标名不能为空")

        goal_type = str(kwargs.get("type") or DEFAULT_TYPE).strip()
        if goal_type not in VALID_TYPES:
            return ToolResult.failure(
                f"未知目标类型: {goal_type}（应为 {'/'.join(VALID_TYPES)}）"
            )

        deadline = _parse_datetime(kwargs.get("deadline"))
        if kwargs.get("deadline") and deadline is None:
            return ToolResult.failure(
                f"截止时间格式错误: {kwargs.get('deadline')}（应为 YYYY-MM-DD）"
            )

        parent_goal_id = _to_int(kwargs.get("parent_goal_id"))

        try:
            goal = self.goal_manager.create(
                name=name,
                description=str(kwargs.get("description") or ""),
                type=goal_type,
                deadline=deadline,
                parent_goal_id=parent_goal_id,
            )
        except ValueError as exc:
            return ToolResult.failure(str(exc))

        return ToolResult.success(
            f"已创建目标「{goal.name}」(id={goal.id})",
            goal_id=goal.id,
            name=goal.name,
            progress=goal.progress,
            status=goal.status,
        )


class UpdateGoalTool(BaseTool):
    """更新目标（名称/描述/截止时间/进度/状态/备注）。"""

    name = "update_goal"
    description = "更新一条目标，可改名称、描述、截止时间、进度、状态或备注"
    parameters = {
        "goal_id": {"type": "integer", "description": "目标 id", "required": True},
        "name": {"type": "string", "description": "目标名"},
        "description": {"type": "string", "description": "目标描述"},
        "deadline": {"type": "string", "description": "截止时间 YYYY-MM-DD"},
        "progress": {"type": "integer", "description": "进度 0-100（100 自动完成）"},
        "status": {"type": "string", "description": f"状态 {'/'.join(VALID_STATUSES)}"},
        "notes": {"type": "string", "description": "备注"},
    }

    # 允许通过该工具修改的字段白名单
    _FIELDS = ("name", "description", "deadline", "status", "notes")

    def __init__(self, goal_manager: Any) -> None:
        self.goal_manager = goal_manager

    def run(self, **kwargs: Any) -> ToolResult:
        goal_id = _to_int(kwargs.get("goal_id"))
        if goal_id is None:
            return ToolResult.failure("缺少有效的 goal_id")

        goal = self.goal_manager.get(goal_id)
        if goal is None:
            return ToolResult.failure(f"目标不存在: id={goal_id}")

        # 收集并校验非进度字段
        fields: dict[str, Any] = {}
        for key in self._FIELDS:
            if kwargs.get(key) is not None:
                fields[key] = kwargs[key]

        if "name" in fields and not str(fields["name"]).strip():
            return ToolResult.failure("目标名不能为空")

        if "deadline" in fields:
            dt = _parse_datetime(fields["deadline"])
            if dt is None:
                return ToolResult.failure(
                    f"截止时间格式错误: {fields['deadline']}（应为 YYYY-MM-DD）"
                )
            fields["deadline"] = dt

        if "status" in fields:
            if str(fields["status"]) not in VALID_STATUSES:
                return ToolResult.failure(
                    f"未知状态: {fields['status']}（应为 {'/'.join(VALID_STATUSES)}）"
                )

        # 校验并准备进度
        progress = None
        if kwargs.get("progress") is not None:
            progress = _to_int(kwargs.get("progress"))
            if progress is None or not (0 <= progress <= 100):
                return ToolResult.failure("progress 需为 0-100 的整数")

        # 先应用普通字段，再应用进度（进度为 100 时会自动置为已完成）
        if fields:
            goal = self.goal_manager.update(goal_id, **fields)
        if progress is not None:
            goal = self.goal_manager.set_progress(goal_id, progress)

        return ToolResult.success(
            f"目标已更新 (id={goal_id})",
            goal_id=goal.id,
            progress=goal.progress,
            status=goal.status,
        )


class DeleteGoalTool(BaseTool):
    """删除目标。"""

    name = "delete_goal"
    description = "按 id 删除目标"
    parameters = {
        "goal_id": {"type": "integer", "description": "目标 id", "required": True},
    }

    def __init__(self, goal_manager: Any) -> None:
        self.goal_manager = goal_manager

    def run(self, **kwargs: Any) -> ToolResult:
        goal_id = _to_int(kwargs.get("goal_id"))
        if goal_id is None:
            return ToolResult.failure("缺少有效的 goal_id")
        if self.goal_manager.get(goal_id) is None:
            return ToolResult.failure(f"目标不存在: id={goal_id}")
        self.goal_manager.delete(goal_id)
        return ToolResult.success(f"目标已删除 (id={goal_id})", goal_id=goal_id)


class GetGoalsTool(BaseTool):
    """列出目标（可按类型/状态/父目标过滤）。"""

    name = "get_goals"
    description = "列出目标，可按类型（year/month/week）、状态或父目标过滤"
    parameters = {
        "type": {"type": "string", "description": "目标类型 year/month/week"},
        "status": {"type": "string", "description": f"状态 {'/'.join(VALID_STATUSES)}"},
        "parent_goal_id": {"type": "integer", "description": "父目标 id 过滤"},
    }

    def __init__(self, goal_manager: Any) -> None:
        self.goal_manager = goal_manager

    def run(self, **kwargs: Any) -> ToolResult:
        type_text = kwargs.get("type")
        if type_text is not None and str(type_text) not in VALID_TYPES:
            return ToolResult.failure(
                f"未知目标类型: {type_text}（应为 {'/'.join(VALID_TYPES)}）"
            )

        status_text = kwargs.get("status")
        if status_text is not None and str(status_text) not in VALID_STATUSES:
            return ToolResult.failure(
                f"未知状态: {status_text}（应为 {'/'.join(VALID_STATUSES)}）"
            )

        parent_goal_id = _to_int(kwargs.get("parent_goal_id"))

        goals = self.goal_manager.list(
            status=str(status_text) if status_text is not None else None,
            type=str(type_text) if type_text is not None else None,
            parent_goal_id=parent_goal_id,
        )
        items = [
            {
                "id": g.id,
                "name": g.name,
                "type": g.type,
                "progress": g.progress,
                "status": g.status,
            }
            for g in goals
        ]
        return ToolResult.success(f"共 {len(items)} 条目标", goals=items)


class UpdateGoalProgressTool(BaseTool):
    """更新目标进度（100 自动标记完成）。"""

    name = "update_goal_progress"
    description = "更新目标进度 0-100，进度为 100 时自动标记为已完成"
    parameters = {
        "goal_id": {"type": "integer", "description": "目标 id", "required": True},
        "progress": {"type": "integer", "description": "进度 0-100", "required": True},
    }

    def __init__(self, goal_manager: Any) -> None:
        self.goal_manager = goal_manager

    def run(self, **kwargs: Any) -> ToolResult:
        goal_id = _to_int(kwargs.get("goal_id"))
        if goal_id is None:
            return ToolResult.failure("缺少有效的 goal_id")
        progress = _to_int(kwargs.get("progress"))
        if progress is None or not (0 <= progress <= 100):
            return ToolResult.failure("progress 需为 0-100 的整数")
        if self.goal_manager.get(goal_id) is None:
            return ToolResult.failure(f"目标不存在: id={goal_id}")

        goal = self.goal_manager.set_progress(goal_id, progress)
        return ToolResult.success(
            f"目标进度已更新 (id={goal_id}, {progress}%)",
            goal_id=goal.id,
            progress=goal.progress,
            status=goal.status,
        )


def build_goal_tools(goal_manager: Any) -> list[BaseTool]:
    """构建全部目标工具。"""
    return [
        CreateGoalTool(goal_manager),
        UpdateGoalTool(goal_manager),
        DeleteGoalTool(goal_manager),
        GetGoalsTool(goal_manager),
        UpdateGoalProgressTool(goal_manager),
    ]
