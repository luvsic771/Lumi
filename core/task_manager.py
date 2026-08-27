"""任务服务层：封装 Task 表的增删改查与状态流转。

设计要点：
- 完成/重开维护 completed_at 与状态的一致性；
- 删除为物理删除（任务无回收站需求）；
- 支持按状态 / 分类 / 关键词筛选，默认按创建时间倒序。
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterable

from sqlalchemy.orm import Session, sessionmaker

from core.models import Task, TaskStatus

# 允许通过 update() 修改的字段白名单
_UPDATABLE_FIELDS = frozenset(
    {"title", "content", "category", "priority", "status", "due_at", "remind_at", "reminded"}
)

DEFAULT_CATEGORY = "默认"
CATEGORY_PRESETS = ("默认", "工作", "学习", "生活", "健身")


class TaskManager:
    """任务数据访问服务。"""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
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
    ) -> Task:
        """创建任务（标题必填）。"""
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
            )
            session.add(task)
            session.flush()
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
    ) -> list[Task]:
        """查询任务列表，默认按创建时间倒序。

        :param status: 按状态过滤；None 表示全部（含已完成）
        :param category: 按分类过滤
        :param keyword: 标题/内容模糊匹配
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
            tasks = query.order_by(Task.created_at.desc()).all()
            return list(tasks)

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
            return task

    def complete(self, task_id: int) -> Task:
        """标记完成。"""
        return self.set_status(task_id, TaskStatus.COMPLETED)

    def reopen(self, task_id: int) -> Task:
        """重新打开（回到待办）。"""
        return self.set_status(task_id, TaskStatus.PENDING)

    def delete(self, task_id: int) -> None:
        """物理删除任务。"""
        with self._session() as session:
            task = session.get(Task, task_id)
            if task is not None:
                session.delete(task)

    def _session(self):
        """内部会话上下文（提交/回滚/关闭）。"""
        from core.database import session_scope

        return session_scope(self._factory)
