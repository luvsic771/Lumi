"""专注（Focus）Agent 工具：查询专注记录与今日专注统计。

复用 core.focus_manager.FocusManager 的契约方法（见 docs/V2_CONTRACT.md 第 2.4 节）：
- today_stats       -> {count, minutes}
- records_by_date   -> list[Focus]
- history(limit)    -> list[Focus]（无日期时的兜底来源）
本模块只依赖工具的抽象接口（BaseTool / ToolResult），不直接 import FocusManager，
可独立用最小 stub 测试。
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


def _record_dict(record: Any) -> dict[str, Any]:
    """将专注记录序列化为工具返回字典。"""
    start = getattr(record, "start_at", None)
    return {
        "id": getattr(record, "id", None),
        "start": start.isoformat() if start else None,
        "duration_min": getattr(record, "duration_min", None),
        "finished": getattr(record, "finished", False),
        "task_id": getattr(record, "task_id", None),
    }


class GetFocusRecordsTool(BaseTool):
    """查询专注记录（按日期或最近记录）。"""

    name = "get_focus_records"
    description = (
        "查询专注记录：可指定日期（YYYY-MM-DD），或仅给 limit 返回最近若干条"
    )
    parameters = {
        "date": {"type": "string", "description": "日期 YYYY-MM-DD"},
        "limit": {"type": "integer", "description": "返回记录最大条数"},
    }

    def __init__(self, focus_manager: Any) -> None:
        self.focus_manager = focus_manager

    def run(self, **kwargs: Any) -> ToolResult:
        date_text = kwargs.get("date")
        limit_raw = kwargs.get("limit")
        limit = None
        if limit_raw is not None:
            try:
                limit = int(limit_raw)
            except (TypeError, ValueError):
                return ToolResult.failure("limit 需为整数")
            if limit <= 0:
                return ToolResult.failure("limit 需为正整数")

        if date_text is not None:
            date_text = str(date_text).strip()
            if not date_text or not _is_valid_date(date_text):
                return ToolResult.failure(
                    f"日期格式错误: {date_text or '(空)'}（应为 YYYY-MM-DD）"
                )
            records = list(self.focus_manager.records_by_date(date_text))
        else:
            records = list(self.focus_manager.history(limit=limit if limit else 20))

        if limit is not None:
            records = records[:limit]

        items = [_record_dict(r) for r in records]
        return ToolResult.success(f"共 {len(items)} 条专注记录", records=items)


class TodayFocusMinutesTool(BaseTool):
    """查询今日专注统计。"""

    name = "today_focus_minutes"
    description = "查询今日专注统计：专注分钟数与完成的番茄数"
    parameters: dict[str, dict[str, Any]] = {}

    def __init__(self, focus_manager: Any) -> None:
        self.focus_manager = focus_manager

    def run(self, **kwargs: Any) -> ToolResult:
        stats = self.focus_manager.today_stats()
        minutes = stats.get("minutes", 0)
        count = stats.get("count", 0)
        return ToolResult.success(
            f"今日专注 {minutes} 分钟，完成 {count} 个番茄", minutes=minutes, count=count
        )


def build_focus_tools(focus_manager: Any) -> list[BaseTool]:
    """构建全部专注工具。"""
    return [
        GetFocusRecordsTool(focus_manager),
        TodayFocusMinutesTool(focus_manager),
    ]
