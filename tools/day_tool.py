"""跨天 / 顺延（Day）Agent 工具：今日任务、按日查询、历史日期、任务顺延。

复用 core.day_manager.DayManager 与 core.task_manager.TaskManager 的契约方法
（见 docs/V2_CONTRACT.md 第 2.1 / 2.2 节）：
- DayManager: today / carry_forward
- TaskManager: list_today / list_by_date / list_history_dates
本模块只依赖工具的抽象接口（BaseTool / ToolResult），不直接 import 具体服务，
便于在服务尚未落地时用最小 stub 独立测试。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from tools.base import BaseTool, ToolResult


def _is_valid_date(date_text: str) -> bool:
    """校验日期是否为 YYYY-MM-DD。"""
    try:
        datetime.strptime(date_text, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _status_value(task: Any) -> str:
    """读取任务状态（兼容枚举 .value 与裸字符串）。"""
    status = getattr(task, "status", "")
    return getattr(status, "value", status)


def _task_dict(task: Any) -> dict[str, Any]:
    """将任务序列化为工具返回字典（缺字段用 None 兜底）。"""
    due_at = getattr(task, "due_at", None)
    remind_at = getattr(task, "remind_at", None)
    return {
        "id": getattr(task, "id", None),
        "title": getattr(task, "title", ""),
        "status": _status_value(task),
        "category": getattr(task, "category", ""),
        "priority": getattr(task, "priority", None),
        "date": getattr(task, "date", None),
        "due_at": due_at.isoformat() if due_at else None,
        "remind_at": remind_at.isoformat() if remind_at else None,
    }


class GetTodayTasksTool(BaseTool):
    """查询今日任务（含完成统计）。"""

    name = "get_today_tasks"
    description = "查询今日全部任务，返回日期、完成数与总数，以及任务列表"
    parameters: dict[str, dict[str, Any]] = {}

    def __init__(self, day_manager: Any, task_manager: Any) -> None:
        self.day_manager = day_manager
        self.task_manager = task_manager

    def run(self, **kwargs: Any) -> ToolResult:
        tasks = list(self.task_manager.list_today())
        total = len(tasks)
        completed = sum(1 for t in tasks if _status_value(t) == "completed")
        date = self.day_manager.today()
        return ToolResult.success(
            f"今日（{date}）共 {total} 条任务，已完成 {completed} 条",
            date=date,
            completed=completed,
            total=total,
            tasks=[_task_dict(t) for t in tasks],
        )


class GetTasksByDateTool(BaseTool):
    """按日期查询任务。"""

    name = "get_tasks_by_date"
    description = "查询指定归属日（YYYY-MM-DD）的任务列表"
    parameters = {
        "date": {"type": "string", "description": "日期 YYYY-MM-DD", "required": True},
    }

    def __init__(self, day_manager: Any, task_manager: Any) -> None:
        self.day_manager = day_manager
        self.task_manager = task_manager

    def run(self, **kwargs: Any) -> ToolResult:
        date_text = str(kwargs.get("date", "")).strip()
        if not date_text or not _is_valid_date(date_text):
            return ToolResult.failure(
                f"日期格式错误: {date_text or '(空)'}（应为 YYYY-MM-DD）"
            )
        tasks = list(self.task_manager.list_by_date(date_text))
        return ToolResult.success(
            f"{date_text} 共 {len(tasks)} 条任务",
            date=date_text,
            tasks=[_task_dict(t) for t in tasks],
        )


class GetHistoryTool(BaseTool):
    """查询有任务的历史日期（倒序）。"""

    name = "get_history"
    description = "查询有任务的历史日期列表（按日期倒序），可限制条数"
    parameters = {
        "limit": {"type": "integer", "description": "返回最大日期数量，默认 30"},
    }

    def __init__(self, day_manager: Any, task_manager: Any) -> None:
        self.day_manager = day_manager
        self.task_manager = task_manager

    def run(self, **kwargs: Any) -> ToolResult:
        limit_raw = kwargs.get("limit")
        limit = None
        if limit_raw is not None:
            try:
                limit = int(limit_raw)
            except (TypeError, ValueError):
                return ToolResult.failure("limit 需为整数")
            if limit <= 0:
                return ToolResult.failure("limit 需为正整数")

        if limit is not None:
            dates = self.task_manager.list_history_dates(limit=limit)
        else:
            dates = self.task_manager.list_history_dates()
        dates = list(dates)
        return ToolResult.success(
            f"共 {len(dates)} 个历史日期", dates=dates, total=len(dates)
        )


class CarryForwardTaskTool(BaseTool):
    """将任务顺延为今日新任务（原任务保留）。"""

    name = "carry_forward_task"
    description = "把历史任务复制为一条新的今日任务（原任务保留），用于『顺延到今天』"
    parameters = {
        "task_id": {"type": "integer", "description": "任务 id", "required": True},
    }

    def __init__(self, day_manager: Any, task_manager: Any) -> None:
        self.day_manager = day_manager
        self.task_manager = task_manager

    def run(self, **kwargs: Any) -> ToolResult:
        try:
            task_id = int(kwargs.get("task_id"))
        except (TypeError, ValueError):
            return ToolResult.failure("缺少有效的 task_id")
        try:
            new_task = self.day_manager.carry_forward(task_id)
        except ValueError as exc:
            return ToolResult.failure(str(exc))
        new_date = getattr(new_task, "date", None) or self.day_manager.today()
        return ToolResult.success(
            f"任务已顺延到今天（新任务 id={new_task.id}）",
            new_task_id=new_task.id,
            title=getattr(new_task, "title", ""),
            date=new_date,
        )


def build_day_tools(day_manager: Any, task_manager: Any) -> list[BaseTool]:
    """构建全部跨天/顺延工具。"""
    return [
        GetTodayTasksTool(day_manager, task_manager),
        GetTasksByDateTool(day_manager, task_manager),
        GetHistoryTool(day_manager, task_manager),
        CarryForwardTaskTool(day_manager, task_manager),
    ]
