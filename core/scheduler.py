"""时间调度器：用 QTimer 周期驱动提醒扫描与跨天检测。

运行于 GUI 主线程（QTimer 依赖事件循环），间隔来自配置
reminder.scan_interval_seconds（默认 15 秒）。
每次 tick：先做 V2 跨天检测（DayManager.ensure_today），再扫描到期提醒。
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, QTimer

from core.reminder import ReminderService


class ReminderScheduler(QObject):
    """周期驱动：跨天检测 + 提醒扫描。"""

    def __init__(
        self,
        reminder_service: ReminderService,
        interval_ms: int,
        day_manager=None,                      # noqa: ANN001  # V2 DayManager（可选）
        on_day_changed: Callable[[dict], None] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = reminder_service
        self._day_manager = day_manager
        self._on_day_changed = on_day_changed
        self._timer = QTimer(self)
        self._timer.setInterval(max(1000, interval_ms))
        self._timer.timeout.connect(self._on_tick)

    def start(self) -> None:
        """启动定时扫描。"""
        self._timer.start()

    def stop(self) -> None:
        """停止定时扫描。"""
        self._timer.stop()

    def scan_now(self) -> None:
        """立即执行一次（启动/手动触发）：跨天检测 + 提醒扫描。"""
        self._on_tick()

    def _on_tick(self) -> None:
        """一次 tick：先跨天检测（运行中跨过 00:00 自动归档），再扫描提醒。"""
        if self._day_manager is not None:
            day_info = self._day_manager.ensure_today()
            if day_info is not None and self._on_day_changed is not None:
                self._on_day_changed(day_info)
        self._service.scan()
