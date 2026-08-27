"""任务工具：Agent 创建 / 查询 / 完成 / 删除任务。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from core.models import TaskStatus
from core.task_manager import TaskManager
from tools.base import BaseTool, ToolResult


def _parse_datetime(value: Any) -> datetime | None:
    """解析工具入参中的时间（ISO 或 YYYY-MM-DD HH:MM）。"""
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


class CreateTaskTool(BaseTool):
    """创建任务（可带内容/分类/优先级/截止/提醒时间）。"""

    name = "create_task"
    description = "创建一条待办任务，可指定标题、内容、分类、优先级、截止时间与提醒时间"
    parameters = {
        "title": {"type": "string", "description": "任务标题", "required": True},
        "content": {"type": "string", "description": "任务内容"},
        "category": {"type": "string", "description": "分类，默认学习"},
        "priority": {"type": "integer", "description": "优先级 1高 2中 3低，默认2"},
        "due_at": {"type": "string", "description": "截止时间 YYYY-MM-DD HH:MM"},
        "remind_at": {"type": "string", "description": "提醒时间 YYYY-MM-DD HH:MM"},
    }

    def __init__(self, task_manager: TaskManager) -> None:
        self.task_manager = task_manager

    def run(self, **kwargs: Any) -> ToolResult:
        title = str(kwargs.get("title", "")).strip()
        if not title:
            return ToolResult.failure("任务标题不能为空")
        try:
            task = self.task_manager.create(
                title=title,
                content=str(kwargs.get("content", "") or ""),
                category=str(kwargs.get("category") or "学习"),
                priority=int(kwargs.get("priority") or 2),
                due_at=_parse_datetime(kwargs.get("due_at")),
                remind_at=_parse_datetime(kwargs.get("remind_at")),
            )
        except ValueError as exc:
            return ToolResult.failure(str(exc))
        return ToolResult.success(
            f"已创建任务「{task.title}」(id={task.id})",
            task_id=task.id,
            title=task.title,
            remind_at=task.remind_at.isoformat() if task.remind_at else None,
        )


class ListTasksTool(BaseTool):
    """列出任务（按状态/分类筛选）。"""

    name = "list_tasks"
    description = "列出任务，可按状态（pending/in_progress/completed）或分类筛选"
    parameters = {
        "status": {"type": "string", "description": "状态过滤"},
        "category": {"type": "string", "description": "分类过滤"},
    }

    def __init__(self, task_manager: TaskManager) -> None:
        self.task_manager = task_manager

    def run(self, **kwargs: Any) -> ToolResult:
        status_text = kwargs.get("status")
        status = None
        if status_text:
            try:
                status = TaskStatus(str(status_text))
            except ValueError:
                return ToolResult.failure(f"未知状态: {status_text}")
        tasks = self.task_manager.list(
            status=status, category=str(kwargs.get("category") or "") or None
        )
        items = [
            {
                "id": t.id,
                "title": t.title,
                "status": t.status.value,
                "priority": t.priority,
                "remind_at": t.remind_at.isoformat() if t.remind_at else None,
            }
            for t in tasks
        ]
        return ToolResult.success(f"共 {len(items)} 条任务", tasks=items)


class CompleteTaskTool(BaseTool):
    """完成任务。"""

    name = "complete_task"
    description = "按 id 将任务标记为完成"
    parameters = {
        "task_id": {"type": "integer", "description": "任务 id", "required": True},
    }

    def __init__(self, task_manager: TaskManager) -> None:
        self.task_manager = task_manager

    def run(self, **kwargs: Any) -> ToolResult:
        try:
            task_id = int(kwargs["task_id"])
        except (KeyError, TypeError, ValueError):
            return ToolResult.failure("缺少有效的 task_id")
        if self.task_manager.get(task_id) is None:
            return ToolResult.failure(f"任务不存在: id={task_id}")
        self.task_manager.complete(task_id)
        return ToolResult.success(f"任务已完成 (id={task_id})", task_id=task_id)


class DeleteTaskTool(BaseTool):
    """删除任务。"""

    name = "delete_task"
    description = "按 id 删除任务"
    parameters = {
        "task_id": {"type": "integer", "description": "任务 id", "required": True},
    }

    def __init__(self, task_manager: TaskManager) -> None:
        self.task_manager = task_manager

    def run(self, **kwargs: Any) -> ToolResult:
        try:
            task_id = int(kwargs["task_id"])
        except (KeyError, TypeError, ValueError):
            return ToolResult.failure("缺少有效的 task_id")
        if self.task_manager.get(task_id) is None:
            return ToolResult.failure(f"任务不存在: id={task_id}")
        self.task_manager.delete(task_id)
        return ToolResult.success(f"任务已删除 (id={task_id})", task_id=task_id)


def build_task_tools(task_manager: TaskManager) -> list[BaseTool]:
    """构建全部任务工具。"""
    return [
        CreateTaskTool(task_manager),
        ListTasksTool(task_manager),
        CompleteTaskTool(task_manager),
        DeleteTaskTool(task_manager),
    ]
