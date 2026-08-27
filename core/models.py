"""ORM 模型定义：Note / Task / Focus / Memory 四表。

约定：
- 所有表含 created_at / updated_at 审计字段；
- Note 使用软删除（deleted_at），不物理删除；
- Task.status 使用枚举，priority 1=高 2=中 3=低；
- Memory.embedding 预留向量字段（存 JSON 字符串），Phase 3 启用。
"""
from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """所有模型基类。"""


def _now() -> datetime:
    """默认时间戳（本地时间）。"""
    return datetime.now()


class TaskStatus(str, enum.Enum):
    """任务状态。"""

    PENDING = "pending"          # 待办
    IN_PROGRESS = "in_progress"  # 进行中
    COMPLETED = "completed"      # 已完成
    CANCELLED = "cancelled"      # 已取消


class Note(Base):
    """桌面便签。"""

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(20), default="#3B4B8A")  # 便签底色
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)       # 置顶
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # 软删除


class Task(Base):
    """待办任务。"""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200))                    # 标题（必填）
    content: Mapped[str] = mapped_column(Text, default="")             # 内容
    category: Mapped[str] = mapped_column(String(50), default="默认")  # 分类
    priority: Mapped[int] = mapped_column(Integer, default=2)          # 1高 2中 3低
    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus, native_enum=False, length=20),
        default=TaskStatus.PENDING,
    )
    due_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)   # 截止时间
    remind_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # 提醒时间
    reminded: Mapped[bool] = mapped_column(Boolean, default=False)     # 是否已提醒（防重复）
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # 一个任务可有多个番茄钟记录
    focus_sessions: Mapped[list["Focus"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )

    @property
    def is_overdue(self) -> bool:
        """是否已逾期（未完成且截止时间已过）。"""
        return (
            self.status not in (TaskStatus.COMPLETED, TaskStatus.CANCELLED)
            and self.due_at is not None
            and self.due_at < _now()
        )


class Focus(Base):
    """番茄钟记录。"""

    __tablename__ = "focus_sessions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    task: Mapped[Optional["Task"]] = relationship(back_populates="focus_sessions")
    start_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    end_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    duration_min: Mapped[int] = mapped_column(Integer, default=25)     # 计划时长（分钟）
    finished: Mapped[bool] = mapped_column(Boolean, default=False)     # 是否完成
    note: Mapped[str] = mapped_column(String(200), default="")         # 备注


class Memory(Base):
    """AI 记忆：会话 / 事实 / 偏好。"""

    __tablename__ = "memories"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(20), default="fact")      # session/fact/preference
    key: Mapped[str] = mapped_column(String(100), default="")          # 记忆键（检索用）
    content: Mapped[str] = mapped_column(Text, default="")             # 记忆内容
    embedding: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # 预留向量（JSON）
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_access_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
