"""跨天管理：今日归属日判定、跨天检测与未完成任务顺延。

设计要点：
- 归属日与 last_active_date 解耦：今日 = date.today()；上次活跃日来自 config.app.last_active_date；
- ensure_today() 在启动/定时调用：跨天则更新 last_active_date 并持久化，返回变化字典；
- 顺延采用「复制为新今日任务」而非搬移：原任务保留在原日期，历史保持真实、任务不丢失。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from core.models import Task, TaskStatus, _today_str
from core.task_manager import clone_task_for_today


class DayManager:
    """跨天 / 顺延服务。"""

    def __init__(self, session_factory: sessionmaker[Session], config) -> None:  # noqa: ANN001
        self._factory = session_factory
        self._config = config

    # ---- 归属日与跨天 ----
    def today(self) -> str:
        """当前归属日 "YYYY-MM-DD"。"""
        return _today_str()

    def last_active_date(self) -> str | None:
        """上次活跃日（来自 config.app.last_active_date）。"""
        return getattr(self._config.app, "last_active_date", None)

    def ensure_today(self) -> dict | None:
        """跨天检测：跨天则更新 last_active_date 并持久化，返回变化信息；否则返回 None。

        - 首次（last_active_date 为空）：仅初始化今天，不视为跨天事件，返回 None；
        - 已跨天（上次 != 今天）：更新 config.app.last_active_date = 今天并持久化，
          返回 {"old_date": <旧>, "new_date": <新>}；
        - 未跨天（上次 == 今天）：返回 None。
        """
        new_date = self.today()
        old_date = self.last_active_date()
        if old_date == new_date:
            return None

        # 持久化到 config.yaml（写盘隔离由调用方 monkeypatch DEFAULT_CONFIG_PATH 保证）
        self._config.app.last_active_date = new_date
        self._persist_config()

        if old_date is None:
            # 首次初始化：无旧日期可报告，不算跨天事件
            return None
        return {"old_date": old_date, "new_date": new_date}

    def _persist_config(self) -> None:
        """把配置写回 yaml（仅 app 节，避免覆盖 ai/api_key 等手工字段）。"""
        from core.config import save_config

        save_config(self._config, sections=("app",))

    # ---- 未完成与顺延 ----
    def pending_by_date(self, date: str) -> list[Task]:
        """某归属日未完成任务（未完成 = 待办或进行中），供顺延。"""
        with self._session() as session:
            tasks = (
                session.query(Task)
                .filter(
                    Task.date == date,
                    Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS]),
                )
                .order_by(Task.created_at.asc())
                .all()
            )
            return list(tasks)

    def carry_forward(self, task_id: int) -> Task:
        """把指定任务复制为新今日任务（原任务保留），返回新任务。"""
        return clone_task_for_today(self._factory, task_id)

    def carry_all_pending(self, date: str | None = None) -> list[Task]:
        """一键顺延指定日（默认昨天）未完成任务到今天。

        逐个把该日未完成任务复制为新的今日任务，原任务保留；返回新任务列表。
        """
        from datetime import timedelta

        target = date or (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        pending = self.pending_by_date(target)
        return [self.carry_forward(t.id) for t in pending]

    def _session(self):
        """内部会话上下文（提交/回滚/关闭）。"""
        from core.database import session_scope

        return session_scope(self._factory)
