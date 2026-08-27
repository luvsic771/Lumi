"""番茄钟页面：环形进度计时 + 会话控制 + 今日统计。

状态机：idle -> running -> paused -> running ... -> 完成(finish) / 重置(reset)。
专注完成或中断时写入 Focus 表（FocusManager）。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.focus_manager import FocusManager
from core.task_manager import TaskManager

# 可选专注时长（分钟）
DURATION_OPTIONS = (25, 45, 90)


class RingProgress(QWidget):
    """环形进度控件（自绘）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ratio = 1.0
        self._text = "25:00"
        self.setFixedSize(260, 260)

    def set_progress(self, ratio: float, text: str) -> None:
        """更新进度（0~1）与中央文本。"""
        self._ratio = max(0.0, min(1.0, ratio))
        self._text = text
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        side = min(self.width(), self.height())
        margin = 14
        rect = self.rect().adjusted(margin, margin, -margin, -margin)
        pen_width = max(8, side // 26)

        # 背景环
        painter.setPen(QPen(QColor("#2A3150"), pen_width, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.drawArc(rect, 0, 360 * 16)

        # 前景弧（从 12 点方向顺时针）
        painter.setPen(QPen(QColor("#4A6CF7"), pen_width, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.drawArc(rect, 90 * 16, int(-self._ratio * 360 * 16))

        # 中央时间文本
        font = QFont("Microsoft YaHei UI", 30)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#E8EAF2"))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)
        painter.end()


class PomodoroView(QWidget):
    """番茄钟管理面板（主窗口「番茄钟」页）。"""

    def __init__(self, focus_manager: FocusManager, task_manager: TaskManager,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.focus_manager = focus_manager
        self.task_manager = task_manager
        self._duration_min = DURATION_OPTIONS[0]
        self._total_seconds = self._duration_min * 60
        self._remaining_seconds = self._total_seconds
        self._state = "idle"  # idle / running / paused
        self._build_ui()
        self._refresh_stats()

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_tick)

    # ---- UI ----
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("🍅 番茄钟")
        title.setObjectName("PageTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.stats_label = QLabel("")
        self.stats_label.setObjectName("PomodoroStats")
        header.addWidget(self.stats_label)
        layout.addLayout(header)

        # 环形进度
        self.ring = RingProgress()
        ring_row = QHBoxLayout()
        ring_row.addStretch(1)
        ring_row.addWidget(self.ring)
        ring_row.addStretch(1)
        layout.addLayout(ring_row)

        # 选项行：时长 / 关联任务
        options = QHBoxLayout()
        options.setSpacing(8)

        self.duration_combo = QComboBox()
        self.duration_combo.setObjectName("FilterCombo")
        for minutes in DURATION_OPTIONS:
            self.duration_combo.addItem(f"{minutes} 分钟")
        self.duration_combo.currentIndexChanged.connect(self._on_duration_changed)
        options.addWidget(self.duration_combo)

        self.task_combo = QComboBox()
        self.task_combo.setObjectName("FilterCombo")
        options.addWidget(self.task_combo, 1)
        layout.addLayout(options)

        # 控制按钮
        buttons = QHBoxLayout()
        buttons.setSpacing(10)

        self.start_btn = QPushButton("▶ 开始专注")
        self.start_btn.setObjectName("PrimaryButton")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.clicked.connect(self._on_start_pause)
        buttons.addWidget(self.start_btn)

        self.reset_btn = QPushButton("重置")
        self.reset_btn.setObjectName("PopupButton")
        self.reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_btn.clicked.connect(self._on_reset)
        buttons.addWidget(self.reset_btn)

        self.finish_btn = QPushButton("✓ 完成")
        self.finish_btn.setObjectName("PopupButton")
        self.finish_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.finish_btn.clicked.connect(self._on_finish)
        buttons.addWidget(self.finish_btn)
        layout.addLayout(buttons)

        self.state_label = QLabel("空闲中，选择时长开始专注")
        self.state_label.setObjectName("PageHint")
        self.state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.state_label)

        layout.addStretch(1)

    # ---- 数据 ----
    def reload_tasks(self) -> None:
        """刷新关联任务下拉（保留当前选择）。"""
        current_id = self.task_combo.currentData()
        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        self.task_combo.addItem("不关联任务", None)
        for task in self.task_manager.list_active():
            self.task_combo.addItem(task.title, task.id)
        idx = self.task_combo.findData(current_id)
        if idx >= 0:
            self.task_combo.setCurrentIndex(idx)
        self.task_combo.blockSignals(False)

    def _refresh_stats(self) -> None:
        stats = self.focus_manager.today_stats()
        self.stats_label.setText(f"今日完成 {stats['count']} 个 · 专注 {stats['minutes']} 分钟")

    # ---- 交互 ----
    def _on_duration_changed(self, index: int) -> None:
        if self._state != "idle":
            return
        self._duration_min = DURATION_OPTIONS[index]
        self._total_seconds = self._duration_min * 60
        self._remaining_seconds = self._total_seconds
        self._update_display()

    def _on_start_pause(self) -> None:
        if self._state == "idle":
            self.reload_tasks()
            self.focus_manager.start(
                self._duration_min,
                task_id=self.task_combo.currentData(),
            )
            self._state = "running"
            self._timer.start()
            self.state_label.setText("专注中… 加油！")
        elif self._state == "running":
            self._state = "paused"
            self._timer.stop()
            self.state_label.setText("已暂停")
        else:  # paused -> 继续
            self._state = "running"
            self._timer.start()
            self.state_label.setText("专注中… 加油！")
        self._update_buttons()

    def _on_reset(self) -> None:
        self._timer.stop()
        self._state = "idle"
        self._remaining_seconds = self._total_seconds
        self.focus_manager.reset()
        self.state_label.setText("已重置")
        self._update_buttons()
        self._update_display()

    def _on_finish(self) -> None:
        """手动完成：写库并复位。"""
        self._timer.stop()
        if self._state in ("running", "paused"):
            self.focus_manager.finish()
            self._refresh_stats()
        self._state = "idle"
        self._remaining_seconds = self._total_seconds
        self.state_label.setText("专注完成，休息一下吧 🎉")
        self._update_buttons()
        self._update_display()

    def _on_tick(self) -> None:
        self._remaining_seconds -= 1
        if self._remaining_seconds <= 0:
            self._remaining_seconds = 0
            self._timer.stop()
            self.focus_manager.finish()
            self._refresh_stats()
            self._state = "idle"
            self._remaining_seconds = self._total_seconds
            self.state_label.setText("时间到！完成一个番茄 🎉")
            self._update_buttons()
            QApplication.beep()
        self._update_display()

    def _update_buttons(self) -> None:
        if self._state == "running":
            self.start_btn.setText("⏸ 暂停")
        elif self._state == "paused":
            self.start_btn.setText("▶ 继续")
        else:
            self.start_btn.setText("▶ 开始专注")

    def _update_display(self) -> None:
        minutes, seconds = divmod(self._remaining_seconds, 60)
        text = f"{minutes:02d}:{seconds:02d}"
        ratio = self._remaining_seconds / self._total_seconds if self._total_seconds else 0
        self.ring.set_progress(ratio, text)
