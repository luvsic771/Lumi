"""日历/时间工具：查询日程与设置提醒。

当前实现基于任务系统（remind_at / due_at 承载提醒与日程）。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from core.task_manager import TaskManager
from tools.base import BaseTool, ToolResult


class GetScheduleTool(BaseTool):
    """查询指定日期的日程（按提醒时间/截止时间）。"""

    name = "get_schedule"
    description = "查询某天的任务日程，返回当天有提醒或截止时间的任务"
    parameters = {
        "date": {"type": "string", "description": "日期 YYYY-MM-DD，默认今天"},
    }

    def __init__(self, task_manager: TaskManager) -> None:
        self.task_manager = task_manager

    def run(self, **kwargs: Any) -> ToolResult:
        date_text = kwargs.get("date")
        if date_text:
            try:
                day = datetime.strptime(str(date_text), "%Y-%m-%d")
            except ValueError:
                return ToolResult.failure(f"日期格式错误: {date_text}（应为 YYYY-MM-DD）")
        else:
            day = datetime.now()
        day_start = day.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)

        items = []
        for task in self.task_manager.list():
            relevant = task.remind_at or task.due_at
            if relevant and day_start <= relevant < day_end:
                items.append({
                    "id": task.id,
                    "title": task.title,
                    "time": relevant.strftime("%H:%M"),
                    "kind": "提醒" if task.remind_at else "截止",
                    "status": task.status.value,
                })
        items.sort(key=lambda x: x["time"])
        if not items:
            return ToolResult.success(f"{day:%Y-%m-%d} 暂无日程", items=[])
        return ToolResult.success(f"{day:%Y-%m-%d} 共 {len(items)} 项日程", items=items)


class SetReminderTool(BaseTool):
    """设置提醒（创建任务并指定提醒时间）。"""

    name = "set_reminder"
    description = "设置一条提醒：创建任务并指定提醒时间（YYYY-MM-DD HH:MM）"
    parameters = {
        "content": {"type": "string", "description": "提醒内容", "required": True},
        "time": {"type": "string", "description": "提醒时间 YYYY-MM-DD HH:MM", "required": True},
        "category": {"type": "string", "description": "分类，默认学习"},
    }

    def __init__(self, task_manager: TaskManager) -> None:
        self.task_manager = task_manager

    def run(self, **kwargs: Any) -> ToolResult:
        content = str(kwargs.get("content", "")).strip()
        time_text = str(kwargs.get("time", "")).strip()
        if not content:
            return ToolResult.failure("提醒内容不能为空")
        try:
            remind_at = datetime.strptime(time_text, "%Y-%m-%d %H:%M")
        except ValueError:
            return ToolResult.failure(f"时间格式错误: {time_text}（应为 YYYY-MM-DD HH:MM）")
        task = self.task_manager.create(
            title=content,
            category=str(kwargs.get("category") or "学习"),
            remind_at=remind_at,
        )
        return ToolResult.success(
            f"已设置提醒「{task.title}」于 {remind_at:%Y-%m-%d %H:%M}",
            task_id=task.id,
            remind_at=remind_at.isoformat(),
        )


def build_calendar_tools(task_manager: TaskManager) -> list[BaseTool]:
    """构建全部日历工具。"""
    return [
        GetScheduleTool(task_manager),
        SetReminderTool(task_manager),
    ]
