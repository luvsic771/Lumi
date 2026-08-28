"""目标服务层：封装 Goal 表（年→月→周层级）的增删改查与进度/状态流转。

设计要点：
- progress 0-100 钳制；set_progress(100) 自动置状态「已完成」；
- status 使用中文字符串（GOAL_STATUSES），set_status 校验合法性；
- 层级：parent_goal_id 自引用，children()/tree() 供规划页呈现年→月→周。
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QObject, Signal
from sqlalchemy.orm import Session, sessionmaker

from core.models import (
    GOAL_STATUS_NOT_STARTED,
    GOAL_STATUSES,
    Goal,
)

# 允许通过 update() 修改的字段白名单
_UPDATABLE_FIELDS = frozenset(
    {"name", "description", "type", "start_at", "deadline",
     "progress", "status", "notes", "parent_goal_id", "progress_mode"}
)

# V2.1 进度模式：auto=按关联任务完成率自动计算 / manual=手动设置
PROGRESS_MODES = ("auto", "manual")


class GoalManager(QObject):
    """目标数据访问服务。"""

    goal_changed = Signal()  # 目标数据变更（创建/更新/进度/状态/删除），供界面联动刷新

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        super().__init__()
        self._factory = session_factory

    # ---- 创建与读取 ----
    def create(
        self,
        name: str,
        description: str = "",
        type: str = "week",
        start_at: datetime | None = None,
        deadline: datetime | None = None,
        parent_goal_id: int | None = None,
        progress_mode: str = "auto",
    ) -> Goal:
        """创建目标（name 必填）。

        :param progress_mode: auto(按关联任务完成率计算) / manual(手动设置)
        """
        if not name or not name.strip():
            raise ValueError("目标名称不能为空")
        if progress_mode not in PROGRESS_MODES:
            raise ValueError(f"非法进度模式: {progress_mode}")
        with self._session() as session:
            goal = Goal(
                name=name.strip(),
                description=description,
                type=type or "week",
                start_at=start_at,
                deadline=deadline,
                parent_goal_id=parent_goal_id,
                progress=0,
                progress_mode=progress_mode,
                status=GOAL_STATUS_NOT_STARTED,
            )
            session.add(goal)
            session.flush()
        self.goal_changed.emit()  # 提交完成后发出，刷新可见
        return goal

    def get(self, goal_id: int) -> Goal | None:
        """按 id 获取目标。"""
        with self._session() as session:
            return session.get(Goal, goal_id)

    def list(
        self,
        status: str | None = None,
        type: str | None = None,
        parent_goal_id: int | None = None,
    ) -> list[Goal]:
        """查询目标列表，默认按创建时间倒序。

        :param status: 按状态过滤（中文字符串）
        :param type: 按类型过滤 'year'/'month'/'week'
        :param parent_goal_id: 按父目标 id 过滤
        """
        with self._session() as session:
            query = session.query(Goal)
            if status:
                query = query.filter(Goal.status == status)
            if type:
                query = query.filter(Goal.type == type)
            if parent_goal_id is not None:
                query = query.filter(Goal.parent_goal_id == parent_goal_id)
            goals = query.order_by(Goal.created_at.desc()).all()
            return list(goals)

    # ---- 更新与状态流转 ----
    def update(self, goal_id: int, **fields) -> Goal:
        """按白名单更新字段。"""
        with self._session() as session:
            goal = session.get(Goal, goal_id)
            if goal is None:
                raise ValueError(f"目标不存在: id={goal_id}")
            for key, value in fields.items():
                if key in _UPDATABLE_FIELDS:
                    if key == "progress":
                        value = self._clamp_progress(value)
                    setattr(goal, key, value)
            goal.updated_at = datetime.now()
            session.flush()
        self.goal_changed.emit()  # 提交完成后发出
        return goal

    def set_progress(self, goal_id: int, progress: int) -> Goal:
        """设置进度（0-100 钳制）；100 自动置状态「已完成」。"""
        with self._session() as session:
            goal = session.get(Goal, goal_id)
            if goal is None:
                raise ValueError(f"目标不存在: id={goal_id}")
            goal.progress = self._clamp_progress(progress)
            if goal.progress >= 100:
                goal.status = "已完成"
            goal.updated_at = datetime.now()
            session.flush()
        self.goal_changed.emit()  # 提交完成后发出
        return goal

    def set_status(self, goal_id: int, status: str) -> Goal:
        """设置状态（校验合法值）。"""
        if status not in GOAL_STATUSES:
            raise ValueError(f"非法状态: {status}（合法值: {GOAL_STATUSES}）")
        with self._session() as session:
            goal = session.get(Goal, goal_id)
            if goal is None:
                raise ValueError(f"目标不存在: id={goal_id}")
            goal.status = status
            goal.updated_at = datetime.now()
            session.flush()
        self.goal_changed.emit()  # 提交完成后发出
        return goal

    def delete(self, goal_id: int) -> None:
        """物理删除目标。"""
        deleted = False
        with self._session() as session:
            goal = session.get(Goal, goal_id)
            if goal is not None:
                session.delete(goal)
                deleted = True
        if deleted:
            self.goal_changed.emit()  # 提交完成后发出

    # ---- V2.1 进度模式 ----
    def auto_progress(self, goal_id: int) -> tuple[int, int]:
        """关联任务完成情况：(已完成数, 总数)（auto 模式进度数据来源）。"""
        from core.models import Task, TaskStatus

        with self._session() as session:
            tasks = session.query(Task).filter(Task.goal_id == goal_id).all()
        done = sum(1 for t in tasks if t.status == TaskStatus.COMPLETED)
        return done, len(tasks)

    def effective_progress(self, goal_id: int) -> int:
        """实际展示进度：auto=按关联任务完成率计算；manual=存储值。"""
        goal = self.get(goal_id)
        if goal is None:
            return 0
        if getattr(goal, "progress_mode", "manual") == "auto":
            done, total = self.auto_progress(goal_id)
            return int(done / total * 100) if total else 0
        return int(getattr(goal, "progress", 0) or 0)

    # ---- 层级 ----
    def children(self, goal_id: int) -> list[Goal]:
        """子目标（月/周），按创建时间倒序。"""
        with self._session() as session:
            goals = (
                session.query(Goal)
                .filter(Goal.parent_goal_id == goal_id)
                .order_by(Goal.created_at.desc())
                .all()
            )
            return list(goals)

    def tree(self) -> dict[Goal, list[Goal]]:
        """年→月→周 层级邻接表：{目标: [其子目标...]}（供规划页）。"""
        with self._session() as session:
            goals = session.query(Goal).order_by(Goal.created_at.desc()).all()
            children_map: dict[int, list[Goal]] = {}
            for g in goals:
                children_map.setdefault(g.id, [])
                if g.parent_goal_id is not None and g.parent_goal_id != g.id:
                    children_map.setdefault(g.parent_goal_id, []).append(g)
            return {g: children_map.get(g.id, []) for g in goals}

    # ---- 内部 ----
    @staticmethod
    def _clamp_progress(progress: int) -> int:
        """把进度钳制到 0-100。"""
        try:
            value = int(progress)
        except (TypeError, ValueError):
            value = 0
        return max(0, min(100, value))

    def _session(self):
        """内部会话上下文（提交/回滚/关闭）。"""
        from core.database import session_scope

        return session_scope(self._factory)
