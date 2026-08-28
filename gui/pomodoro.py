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
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.config import save_config
from core.focus_manager import FocusManager
from core.task_manager import TaskManager

# 可选专注时长（分钟）
DURATION_OPTIONS = (25, 45, 90)
# 「自定义」在 duration_combo 中的索引
CUSTOM_INDEX = len(DURATION_OPTIONS)
# 用户可自定义范围
CUSTOM_MIN_RANGE = (10, 120)
# 番茄钟默认设置（与 V2 契约 config.pomodoro 一致）
POMODORO_DEFAULTS = {
    "focus_min": 25,
    "short_break_min": 5,
    "long_break_min": 15,
    "long_break_interval": 4,
}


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
                 parent: QWidget | None = None, config=None) -> None:
        super().__init__(parent)
        self.focus_manager = focus_manager
        self.task_manager = task_manager
        self.config = config
        # 从 config.pomodoro 读取（若无则用默认），并同步到 UI
        self._focus_min: int = POMODORO_DEFAULTS["focus_min"]
        self._short_break: int = POMODORO_DEFAULTS["short_break_min"]
        self._long_break: int = POMODORO_DEFAULTS["long_break_min"]
        self._interval: int = POMODORO_DEFAULTS["long_break_interval"]
        self._load_config()
        self._duration_min = self._focus_min
        self._total_seconds = self._duration_min * 60
        self._remaining_seconds = self._total_seconds
        self._state = "idle"  # idle / running / paused
        self._build_ui()
        self._sync_duration_ui_from_internal()
        self._refresh_stats()

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_tick)

    def _load_config(self) -> None:
        """从 config.pomodoro 读取设置（缺键回退默认）。"""
        if self.config is None:
            return
        pomodoro = getattr(self.config, "pomodoro", None)
        if pomodoro is None:
            return
        self._focus_min = int(getattr(pomodoro, "focus_min", self._focus_min))
        self._short_break = int(getattr(pomodoro, "short_break_min", self._short_break))
        self._long_break = int(getattr(pomodoro, "long_break_min", self._long_break))
        self._interval = int(getattr(pomodoro, "long_break_interval", self._interval))

    def _persist_config(self) -> None:
        """把当前设置写回 config.pomodoro（兼容旧版无 pomodoro 节）。"""
        if self.config is None:
            return
        pomodoro = getattr(self.config, "pomodoro", None)
        if pomodoro is None:
            return  # Development 尚未新增 pomodoro 节时不写库，避免报错
        try:
            pomodoro.focus_min = self._focus_min
            pomodoro.short_break_min = self._short_break
            pomodoro.long_break_min = self._long_break
            pomodoro.long_break_interval = self._interval
            save_config(self.config, sections=("pomodoro",))
        except Exception:  # noqa: BLE001  # 假 config 无 pomodoro 属性时静默
            pass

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

        # 选项行：时长（含自定义） / 关联任务
        options = QHBoxLayout()
        options.setSpacing(8)

        self.duration_combo = QComboBox()
        self.duration_combo.setObjectName("FilterCombo")
        for minutes in DURATION_OPTIONS:
            self.duration_combo.addItem(f"{minutes} 分钟", minutes)
        self.duration_combo.addItem("自定义", None)
        self.duration_combo.currentIndexChanged.connect(self._on_duration_changed)
        options.addWidget(self.duration_combo)

        self.custom_minutes_spin = QSpinBox()
        self.custom_minutes_spin.setObjectName("FilterSpin")
        self.custom_minutes_spin.setRange(*CUSTOM_MIN_RANGE)
        self.custom_minutes_spin.setSuffix(" 分钟")
        self.custom_minutes_spin.setValue(25)
        self.custom_minutes_spin.setEnabled(False)
        self.custom_minutes_spin.valueChanged.connect(self._on_custom_minutes)
        options.addWidget(self.custom_minutes_spin)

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

        # 休息与周期设置卡片（保存到 config.pomodoro）
        settings_card = QFrame()
        settings_card.setObjectName("Card")
        settings_layout = QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(14, 12, 14, 12)
        settings_layout.setSpacing(8)
        settings_title = QLabel("⚙ 休息与周期设置")
        settings_title.setObjectName("CardTitle")
        settings_layout.addWidget(settings_title)

        breaks = QHBoxLayout()
        breaks.setSpacing(12)
        self.short_break_spin = QSpinBox()
        self.short_break_spin.setObjectName("FilterSpin")
        self.short_break_spin.setRange(1, 60)
        self.short_break_spin.setSuffix(" 分")
        self.short_break_spin.setValue(self._short_break)
        breaks.addWidget(self._labeled_box("短休息", self.short_break_spin))
        self.long_break_spin = QSpinBox()
        self.long_break_spin.setObjectName("FilterSpin")
        self.long_break_spin.setRange(1, 60)
        self.long_break_spin.setSuffix(" 分")
        self.long_break_spin.setValue(self._long_break)
        breaks.addWidget(self._labeled_box("长休息", self.long_break_spin))
        self.long_break_interval_spin = QSpinBox()
        self.long_break_interval_spin.setObjectName("FilterSpin")
        self.long_break_interval_spin.setRange(1, 12)
        self.long_break_interval_spin.setSuffix(" 个")
        self.long_break_interval_spin.setValue(self._interval)
        breaks.addWidget(self._labeled_box("长休间隔", self.long_break_interval_spin))
        breaks.addStretch(1)
        settings_layout.addLayout(breaks)

        self.save_settings_btn = QPushButton("保存设置")
        self.save_settings_btn.setObjectName("PopupButton")
        self.save_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_settings_btn.clicked.connect(self._save_settings)
        settings_layout.addWidget(self.save_settings_btn, 0, Qt.AlignmentFlag.AlignRight)
        layout.addWidget(settings_card)

        layout.addStretch(1)

    @staticmethod
    def _labeled_box(name: str, widget: QWidget) -> QWidget:
        """把名称+控件包成一行（名称在上，控件在下）。"""
        box = QVBoxLayout()
        label = QLabel(name)
        label.setObjectName("PageHint")
        box.addWidget(label)
        box.addWidget(widget)
        w = QWidget()
        w.setLayout(box)
        return w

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
        """切换时长：预设 25/45/90 或「自定义」。"""
        if self._state != "idle":
            return
        if index == CUSTOM_INDEX:
            self.custom_minutes_spin.setEnabled(True)
            self._duration_min = self.custom_minutes_spin.value()
        else:
            self.custom_minutes_spin.setEnabled(False)
            self._duration_min = DURATION_OPTIONS[index]
        self._total_seconds = self._duration_min * 60
        self._remaining_seconds = self._total_seconds
        self._focus_min = self._duration_min
        self._update_display()

    def _on_custom_minutes(self, value: int) -> None:
        """自定义分钟输入变化（仅空闲时生效）。"""
        if self._state != "idle":
            return
        if self.duration_combo.currentIndex() == CUSTOM_INDEX:
            self._duration_min = value
            self._total_seconds = value * 60
            self._remaining_seconds = value * 60
            self._focus_min = value
            self._update_display()

    def _sync_duration_ui_from_internal(self) -> None:
        """构造后把内部 _focus_min 同步到下拉与自定义输入框。"""
        self.duration_combo.blockSignals(True)
        self.custom_minutes_spin.blockSignals(True)
        if self._focus_min in DURATION_OPTIONS:
            self.duration_combo.setCurrentIndex(DURATION_OPTIONS.index(self._focus_min))
            self.custom_minutes_spin.setEnabled(False)
        else:
            self.duration_combo.setCurrentIndex(CUSTOM_INDEX)
            self.custom_minutes_spin.setValue(self._focus_min)
            self.custom_minutes_spin.setEnabled(True)
        self.duration_combo.blockSignals(False)
        self.custom_minutes_spin.blockSignals(False)
        self._duration_min = self._focus_min
        self._total_seconds = self._focus_min * 60
        self._remaining_seconds = self._focus_min * 60

    def _save_settings(self) -> None:
        """保存休息/周期/时长设置到 config.pomodoro。"""
        if self._state != "idle":
            return
        self._short_break = self.short_break_spin.value()
        self._long_break = self.long_break_spin.value()
        self._interval = self.long_break_interval_spin.value()
        self._sync_duration_ui_from_internal()
        self._persist_config()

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
            self.focus_manager.pause()  # V2.1：计时状态统一由 FocusManager 管理
            self._state = "paused"
            self._timer.stop()
            self.state_label.setText("已暂停")
        else:  # paused -> 继续
            self.focus_manager.resume()
            self._state = "running"
            self._timer.start()
            self.state_label.setText("专注中… 加油！")
        self._update_buttons()
        self._update_display()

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
        """每秒刷新：剩余时间统一来自 FocusManager（与当前专注同源）。"""
        remain = self.focus_manager.remaining_seconds()
        if remain <= 0 and self.focus_manager.is_running:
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
        if self._state == "idle" and not self.focus_manager.is_running:
            remain = self._total_seconds  # 空闲：预显本次总时长
        else:
            remain = int(self.focus_manager.remaining_seconds())
        minutes, seconds = divmod(max(0, remain), 60)
        text = f"{minutes:02d}:{seconds:02d}"
        ratio = remain / self._total_seconds if self._total_seconds else 0
        self.ring.set_progress(ratio, text)
