"""时间调度器：用 QTimer 周期驱动提醒扫描。

运行于 GUI 主线程（QTimer 依赖事件循环），间隔来自配置
reminder.scan_interval_seconds（默认 15 秒）。
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer

from core.reminder import ReminderService


class ReminderScheduler(QObject):
    """周期调用 ReminderService.scan() 的调度器。"""

    def __init__(
        self,
        reminder_service: ReminderService,
        interval_ms: int,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = reminder_service
        self._timer = QTimer(self)
        self._timer.setInterval(max(1000, interval_ms))
        self._timer.timeout.connect(self._service.scan)

    def start(self) -> None:
        """启动定时扫描。"""
        self._timer.start()

    def stop(self) -> None:
        """停止定时扫描。"""
        self._timer.stop()

    def scan_now(self) -> None:
        """立即执行一次扫描（供启动/手动触发）。"""
        self._service.scan()
