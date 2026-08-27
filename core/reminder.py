"""提醒服务：扫描到期未提醒的任务并触发回调。

流程：扫描 remind_at <= now 且未提醒且未完成的任务 -> 逐个触发 on_remind 回调
-> 标记 reminded=True（防重复提醒）。

回调由 GUI 层注入（弹出提醒窗口等），本模块保持纯逻辑、可单测。
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from sqlalchemy.orm import Session, sessionmaker

from core.database import session_scope
from core.models import Task, TaskStatus


class ReminderService:
    """到期任务提醒扫描服务。"""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._factory = session_factory
        self.on_remind: Callable[[Task], None] | None = None
        self._scanning = False

    def scan(self) -> list[Task]:
        """扫描一次：返回本次触发的任务列表（已标记提醒）。"""
        if self._scanning:
            return []  # 防重入
        self._scanning = True
        try:
            now = datetime.now()
            due_tasks = self._query_due(now)
            for task in due_tasks:
                self._mark_reminded(task.id)
                if self.on_remind is not None:
                    self.on_remind(task)
            return due_tasks
        finally:
            self._scanning = False

    def _query_due(self, now: datetime) -> list[Task]:
        """查询到期未提醒的未完成任务。"""
        with session_scope(self._factory) as session:
            tasks = (
                session.query(Task)
                .filter(
                    Task.remind_at.isnot(None),
                    Task.remind_at <= now,
                    Task.reminded.is_(False),
                    Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS]),
                )
                .all()
            )
            return list(tasks)

    def _mark_reminded(self, task_id: int) -> None:
        """标记任务已提醒。"""
        with session_scope(self._factory) as session:
            task = session.get(Task, task_id)
            if task is not None:
                task.reminded = True
