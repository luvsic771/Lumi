"""任务服务层：封装 Task 表的增删改查与状态流转。

设计要点：
- 完成/重开维护 completed_at 与状态的一致性；
- 删除为物理删除（任务无回收站需求）；
- 支持按状态 / 分类 / 关键词筛选，默认按创建时间倒序。
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterable

from PySide6.QtCore import QObject, Signal
from sqlalchemy.orm import Session, sessionmaker

from core.models import Task, TaskStatus, _today_str

# 允许通过 update() 修改的字段白名单
_UPDATABLE_FIELDS = frozenset(
    {"title", "content", "category", "priority", "status", "due_at", "remind_at",
     "reminded", "date", "tags", "goal_id"}
)

DEFAULT_CATEGORY = "默认"
CATEGORY_PRESETS = ("默认", "工作", "学习", "生活", "健身")


def clone_task_for_today(factory: sessionmaker[Session], task_id: int) -> Task:
    """把指定任务复制为今日新任务（供顺延），原任务保留。

    公共助手：TaskManager.carry_forward 与 DayManager.carry_forward 均复用此逻辑，
    保证二处顺延行为一致。新任务清空 due_at/remind_at/reminded，状态重置为待办。
    """
    from core.database import session_scope

    with session_scope(factory) as session:
        task = session.get(Task, task_id)
        if task is None:
            raise ValueError(f"任务不存在: id={task_id}")
        new_task = Task(
            title=task.title,
            content=task.content,
            category=task.category,
            priority=task.priority,
            status=TaskStatus.PENDING,
            date=_today_str(),
            tags=task.tags,
            goal_id=task.goal_id,
            due_at=None,
            remind_at=None,
            reminded=False,
        )
        session.add(new_task)
        session.flush()
        return new_task


class TaskManager(QObject):
    """任务数据访问服务。"""

    task_changed = Signal()  # 任务数据变更（创建/更新/状态/删除/顺延），供界面联动刷新

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        super().__init__()
        self._factory = session_factory

    # ---- 创建与读取 ----
    def create(
        self,
        title: str,
        content: str = "",
        category: str = DEFAULT_CATEGORY,
        priority: int = 2,
        due_at: datetime | None = None,
        remind_at: datetime | None = None,
        date: str | None = None,
        tags: str = "",
        goal_id: int | None = None,
    ) -> Task:
        """创建任务（标题必填）。

        :param date: 归属日 "YYYY-MM-DD"，默认今天
        :param tags: 逗号分隔标签，默认空
        :param goal_id: 关联目标 id，默认 None
        """
        if not title or not title.strip():
            raise ValueError("任务标题不能为空")
        with self._session() as session:
            task = Task(
                title=title.strip(),
                content=content,
                category=category or DEFAULT_CATEGORY,
                priority=priority,
                due_at=due_at,
                remind_at=remind_at,
                date=date or _today_str(),
                tags=tags or "",
                goal_id=goal_id,
            )
            session.add(task)
            session.flush()
        self.task_changed.emit()  # 提交完成后发出，刷新可读到新数据
        return task

    def get(self, task_id: int) -> Task | None:
        """按 id 获取任务。"""
        with self._session() as session:
            return session.get(Task, task_id)

    def list(
        self,
        status: TaskStatus | None = None,
        category: str | None = None,
        keyword: str | None = None,
        date: str | None = None,
        tags: str | None = None,
        goal_id: int | None = None,
    ) -> list[Task]:
        """查询任务列表，默认按创建时间倒序。

        :param status: 按状态过滤；None 表示全部（含已完成）
        :param category: 按分类过滤
        :param keyword: 标题/内容模糊匹配
        :param date: 按归属日过滤 "YYYY-MM-DD"
        :param tags: 标签包含匹配（LIKE，命中任意含该子串的标签串）
        :param goal_id: 按关联目标 id 过滤
        """
        with self._session() as session:
            query = session.query(Task)
            if status is not None:
                query = query.filter(Task.status == status)
            if category:
                query = query.filter(Task.category == category)
            if keyword:
                like = f"%{keyword}%"
                query = query.filter(
                    Task.title.like(like) | Task.content.like(like)
                )
            if date:
                query = query.filter(Task.date == date)
            if tags:
                query = query.filter(Task.tags.like(f"%{tags}%"))
            if goal_id is not None:
                query = query.filter(Task.goal_id == goal_id)
            tasks = query.order_by(Task.created_at.desc()).all()
            return list(tasks)

    def list_by_date(self, date: str) -> list[Task]:
        """查询指定归属日的全部任务（含已完成），按创建时间倒序。"""
        with self._session() as session:
            tasks = (
                session.query(Task)
                .filter(Task.date == date)
                .order_by(Task.created_at.desc())
                .all()
            )
            return list(tasks)

    def list_today(self) -> list[Task]:
        """今日任务 = date == 今天。"""
        return self.list_by_date(_today_str())

    def list_history_dates(self, limit: int = 30) -> list[str]:
        """有任务的过去日期（date < 今天），倒序，用于历史 Tab。

        :param limit: 最多返回的日期数
        """
        today = _today_str()
        with self._session() as session:
            rows = (
                session.query(Task.date)
                .filter(Task.date < today)
                .distinct()
                .order_by(Task.date.desc())
                .limit(max(1, limit))
                .all()
            )
            return [r[0] for r in rows]

    def list_active(self) -> list[Task]:
        """未完成的任务（待办 + 进行中）。"""
        with self._session() as session:
            tasks = (
                session.query(Task)
                .filter(Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS]))
                .order_by(Task.created_at.desc())
                .all()
            )
            return list(tasks)

    def categories(self) -> list[str]:
        """返回已使用的分类列表（去重，按使用频率排序）。"""
        with self._session() as session:
            rows = (
                session.query(Task.category)
                .filter(Task.category != "")
                .distinct()
                .all()
            )
            used = {r[0] for r in rows}
        return [c for c in CATEGORY_PRESETS if c in used] + sorted(used - set(CATEGORY_PRESETS))

    # ---- 更新与状态流转 ----
    def update(self, task_id: int, **fields) -> Task:
        """按白名单更新字段。"""
        with self._session() as session:
            task = session.get(Task, task_id)
            if task is None:
                raise ValueError(f"任务不存在: id={task_id}")
            for key, value in fields.items():
                if key in _UPDATABLE_FIELDS:
                    setattr(task, key, value)
            session.flush()
        self.task_changed.emit()  # 提交完成后发出
        return task

    def set_status(self, task_id: int, status: TaskStatus) -> Task:
        """设置任务状态（完成时自动记录 completed_at）。"""
        with self._session() as session:
            task = session.get(Task, task_id)
            if task is None:
                raise ValueError(f"任务不存在: id={task_id}")
            task.status = status
            task.completed_at = datetime.now() if status == TaskStatus.COMPLETED else None
            session.flush()
        self.task_changed.emit()  # 提交完成后发出
        return task

    def complete(self, task_id: int) -> Task:
        """标记完成。"""
        return self.set_status(task_id, TaskStatus.COMPLETED)

    def reopen(self, task_id: int) -> Task:
        """重新打开（回到待办）。"""
        return self.set_status(task_id, TaskStatus.PENDING)

    def carry_forward(self, task_id: int) -> Task:
        """把指定任务复制为今日新任务（原任务保留），返回新任务。

        供手动/Agent 顺延；与 DayManager.carry_forward 行为一致。
        """
        new_task = clone_task_for_today(self._factory, task_id)
        self.task_changed.emit()
        return new_task

    def delete(self, task_id: int) -> None:
        """物理删除任务。"""
        deleted = False
        with self._session() as session:
            task = session.get(Task, task_id)
            if task is not None:
                session.delete(task)
                deleted = True
        if deleted:
            self.task_changed.emit()  # 提交完成后发出

    def _session(self):
        """内部会话上下文（提交/回滚/关闭）。"""
        from core.database import session_scope

        return session_scope(self._factory)
