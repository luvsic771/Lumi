"""番茄钟会话服务：管理专注会话在 Focus 表中的生命周期。

状态机：空闲 -> 进行中(start) -> 完成(finish) / 中断(interrupt)。
每个开始记录一条 Focus 记录，完成或中断时写入结束时间。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session, sessionmaker

from core.database import session_scope
from core.models import Focus


class FocusManager:
    """专注会话数据服务（V2.1：唯一计时状态源，番茄钟/当前专注同源）。"""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._factory = session_factory
        self._current: Focus | None = None
        # V2.1 计时状态：暂停时冻结 elapsed，续跑后连续（不修改 DB start_at）
        self._paused = False
        self._paused_elapsed = 0.0
        self._resume_base: datetime | None = None

    # ---- 会话控制 ----
    @property
    def is_running(self) -> bool:
        """是否处于进行中的专注会话（已开始且未结束）。"""
        return self._current is not None and self._current.end_at is None

    @property
    def is_paused(self) -> bool:
        """是否处于暂停状态。"""
        return self._current is not None and self._paused and self._current.end_at is None

    def state(self) -> str:
        """计时状态：idle / running / paused（今日页与番茄钟共用）。"""
        if self._current is None or self._current.end_at is not None:
            return "idle"
        return "paused" if self._paused else "running"

    # ---- V2.1 计时状态（番茄钟与「当前专注」同源） ----
    def elapsed_seconds(self) -> float:
        """已专注秒数：运行中=实际流逝；暂停=冻结值。"""
        if self._current is None:
            return 0.0
        if self._paused:
            return self._paused_elapsed
        if self._resume_base is not None:
            return self._paused_elapsed + (datetime.now() - self._resume_base).total_seconds()
        return (datetime.now() - self._current.start_at).total_seconds()

    def remaining_seconds(self) -> float:
        """剩余秒数（唯一来源：番茄钟与当前专注显示一致）。"""
        if self._current is None:
            return 0.0
        duration = (getattr(self._current, "duration_min", 25) or 25) * 60
        return max(0.0, duration - self.elapsed_seconds())

    def pause(self) -> None:
        """暂停：冻结当前 elapsed。"""
        if self.is_running and not self._paused:
            self._paused_elapsed = self.elapsed_seconds()
            self._resume_base = None
            self._paused = True

    def resume(self) -> None:
        """继续：以当前时刻为基准续跑（elapsed 连续）。"""
        if self.is_running and self._paused:
            self._resume_base = datetime.now()
            self._paused = False

    def start(self, duration_min: int = 25, task_id: int | None = None,
              note: str = "") -> Focus:
        """开始一个新的专注会话（重复调用先关闭旧会话）。"""
        if self.is_running:
            self.interrupt()
        self._paused = False
        self._paused_elapsed = 0.0
        self._resume_base = None
        with session_scope(self._factory) as session:
            focus = Focus(
                task_id=task_id,
                start_at=datetime.now(),
                duration_min=max(1, duration_min),
                note=note,
            )
            session.add(focus)
            session.flush()
            self._current = focus
            return focus

    def finish(self) -> Focus | None:
        """完成当前会话（记录结束时间，标记完成）。"""
        if self._current is None:
            return None
        with session_scope(self._factory) as session:
            focus = session.get(Focus, self._current.id)
            if focus is None:
                return None
            focus.end_at = datetime.now()
            focus.finished = True
            session.flush()
            self._current = focus
            return focus

    def interrupt(self) -> Focus | None:
        """中断当前会话（记录结束时间，标记未完成）。"""
        if self._current is None:
            return None
        with session_scope(self._factory) as session:
            focus = session.get(Focus, self._current.id)
            if focus is None:
                return None
            if focus.end_at is None:
                focus.end_at = datetime.now()
            session.flush()
            self._current = focus
            return focus

    def reset(self) -> None:
        """丢弃当前会话状态（不写库）。"""
        self._current = None

    # ---- 统计 ----
    def today_stats(self) -> dict:
        """今日统计：完成次数与总专注分钟数。"""
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        with session_scope(self._factory) as session:
            records = (
                session.query(Focus)
                .filter(Focus.start_at >= today_start)
                .all()
            )
        finished = [r for r in records if r.finished and r.end_at]
        # 专注分钟按计划时长计（实际耗时毫秒级无意义）
        total_minutes = sum(r.duration_min for r in finished)
        return {"count": len(finished), "minutes": total_minutes}

    def history(self, limit: int = 20) -> list[Focus]:
        """最近专注记录（按开始时间倒序）。"""
        with session_scope(self._factory) as session:
            records = session.query(Focus).order_by(Focus.start_at.desc()).limit(limit).all()
            return list(records)

    def records_by_date(self, date: str) -> list[Focus]:
        """按日查询专注记录（date 为 "YYYY-MM-DD"，按开始时间倒序）。"""
        with session_scope(self._factory) as session:
            records = (
                session.query(Focus)
                .filter(func.date(Focus.start_at) == date)
                .order_by(Focus.start_at.desc())
                .all()
            )
            return list(records)
