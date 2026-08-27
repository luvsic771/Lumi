"""提醒弹窗：无边框圆角置顶小窗。

显示任务标题/内容/提醒时间；提供「知道了」与「打开任务」两个动作。
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.models import Task


class ReminderPopup(QDialog):
    """到期提醒弹窗。"""

    opened = Signal(int)  # 打开任务（携带 task_id）

    def __init__(self, task: Task, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.task_id = task.id
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(340)
        self._build_ui(task)

    def _build_ui(self, task: Task) -> None:
        container = QWidget()
        container.setObjectName("PopupContainer")
        shadow = QGraphicsDropShadowEffect(container)
        shadow.setBlurRadius(32)
        shadow.setOffset(0, 5)
        shadow.setColor(QColor(0, 0, 0, 160))
        container.setGraphicsEffect(shadow)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        head = QHBoxLayout()
        icon = QLabel("⏰")
        icon.setObjectName("PopupIcon")
        head.addWidget(icon)
        head.addWidget(QLabel("时间到！"), 1)
        layout.addLayout(head)

        title = QLabel(task.title or "未命名任务")
        title.setObjectName("PopupTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        if task.content:
            content = QLabel(task.content)
            content.setObjectName("PopupContent")
            content.setWordWrap(True)
            layout.addWidget(content)

        time_label = QLabel(
            f"提醒时间：{task.remind_at or datetime.now():%Y-%m-%d %H:%M}"
        )
        time_label.setObjectName("PopupMeta")
        layout.addWidget(time_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        open_btn = QPushButton("打开任务")
        open_btn.setObjectName("PrimaryButton")
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(lambda: self.opened.emit(self.task_id))
        buttons.addWidget(open_btn)

        ok_btn = QPushButton("知道了")
        ok_btn.setObjectName("PopupButton")
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.clicked.connect(self.accept)
        buttons.addWidget(ok_btn)
        layout.addLayout(buttons)

        self.setLayout(QVBoxLayout())
        self.layout().setContentsMargins(1, 1, 1, 1)
        self.layout().addWidget(container)

    def show_popup(self) -> None:
        """显示并置顶激活弹窗。"""
        self.adjustSize()
        self.show()
        self.raise_()
        self.activateWindow()
