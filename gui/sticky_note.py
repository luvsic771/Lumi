"""独立悬浮便签窗口。

特点：
- 无边框 + 透明 + 圆角 + 阴影，可拖拽移动、QSizeGrip 缩放；
- 编辑防抖自动保存（500ms），关闭窗口立即保存；
- 支持置顶（窗口级 + 数据级）与颜色切换；
- 删除为软删除，关闭后发出 note_closed 信号通知管理面板。
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QMouseEvent
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizeGrip,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.note_manager import NoteManager
from gui.titlebar_icons import back_icon, pin_icon

# 便签可选配色（深色主题协调）
NOTE_COLORS = ("#3B4B8A", "#5A3B8A", "#3B6E8A", "#3B8A5E", "#8A6E3B", "#8A3B5E")

# 自动保存防抖延迟（毫秒）
SAVE_DELAY_MS = 500


class StickyNoteWindow(QWidget):
    """单个便签的独立悬浮窗口。"""

    note_closed = Signal(int)  # 关闭时携带 note_id

    def __init__(self, manager: NoteManager, note_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.note = manager.get(note_id)
        if self.note is None:
            raise ValueError(f"便签不存在或已删除: id={note_id}")
        self._drag_offset: QPoint | None = None
        self._build_ui()
        self._load_note()
        self._position_near_cursor()

    # ---- UI ----
    def _build_ui(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint  # 便签天然置顶于主窗口之上
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("便签")
        self.resize(300, 340)

        container = QWidget()
        container.setObjectName("StickyWindow")
        shadow = QGraphicsDropShadowEffect(container)
        shadow.setBlurRadius(30)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(0, 0, 0, 140))
        container.setGraphicsEffect(shadow)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(8)

        # 顶部工具行：返回 / 颜色 / 标题 / 置顶 / 删除
        top = QHBoxLayout()
        top.setSpacing(6)

        # 保存并返回（新增返回键，让"编辑完成"有明确出口）
        self.back_btn = QPushButton()
        self.back_btn.setObjectName("StickyToolButton")
        self.back_btn.setIcon(back_icon())
        self.back_btn.setFixedSize(28, 24)
        self.back_btn.setToolTip("保存并返回便签列表")
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.clicked.connect(self._on_back)
        top.addWidget(self.back_btn)

        self.color_btn = QPushButton()
        self.color_btn.setObjectName("StickyColorButton")
        self.color_btn.setFixedSize(18, 18)
        self.color_btn.setToolTip("切换便签颜色")
        self.color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.color_btn.clicked.connect(self._cycle_color)
        top.addWidget(self.color_btn)

        self.title_edit = QLineEdit()
        self.title_edit.setObjectName("StickyTitleEdit")
        self.title_edit.setPlaceholderText("便签标题")
        self.title_edit.setMaxLength(100)
        top.addWidget(self.title_edit, 1)

        self.pin_btn = QPushButton()
        self.pin_btn.setObjectName("StickyToolButton")
        self.pin_btn.setIcon(pin_icon())
        self.pin_btn.setFixedSize(28, 24)
        self.pin_btn.setCheckable(True)
        self.pin_btn.setToolTip("置顶此便签")
        self.pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pin_btn.toggled.connect(self._on_pin_toggled)
        top.addWidget(self.pin_btn)

        self.delete_btn = QPushButton("🗑")
        self.delete_btn.setObjectName("StickyToolButton")
        self.delete_btn.setToolTip("删除便签")
        self.delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_btn.clicked.connect(self._on_delete)
        top.addWidget(self.delete_btn)
        layout.addLayout(top)

        # 内容编辑区
        self.text_edit = QTextEdit()
        self.text_edit.setObjectName("StickyTextEdit")
        self.text_edit.setPlaceholderText("写点什么…")
        layout.addWidget(self.text_edit, 1)

        # 底部：更新时间 + 缩放手柄
        bottom = QHBoxLayout()
        bottom.setSpacing(4)
        self.meta_label = QLabel("")
        self.meta_label.setObjectName("StickyMeta")
        bottom.addWidget(self.meta_label)
        bottom.addStretch(1)
        bottom.addWidget(QSizeGrip(self))
        layout.addLayout(bottom)

        self.setLayout(QVBoxLayout())
        self.layout().setContentsMargins(1, 1, 1, 1)
        self.layout().addWidget(container)

        # 防抖保存
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_DELAY_MS)
        self._save_timer.timeout.connect(self.save)
        self.title_edit.textChanged.connect(self._schedule_save)
        self.text_edit.textChanged.connect(self._schedule_save)

    def _load_note(self) -> None:
        """从数据对象填充界面。"""
        self.title_edit.setText(self.note.title)
        self.text_edit.setPlainText(self.note.content)
        self._apply_color(self.note.color)
        self.pin_btn.setChecked(bool(self.note.pinned))
        self._update_meta()

    # ---- 颜色 ----
    def _apply_color(self, color: str) -> None:
        self.color_btn.setStyleSheet(
            f"background: {color}; border: none; border-radius: 9px;"
        )

    def _cycle_color(self) -> None:
        current = self.note.color
        colors = list(NOTE_COLORS)
        next_color = colors[(colors.index(current) + 1) % len(colors)] if current in colors else colors[0]
        self._apply_color(next_color)
        self.note.color = next_color
        self._schedule_save()

    # ---- 置顶 ----
    def _on_pin_toggled(self, checked: bool) -> None:
        self.note.pinned = checked
        # 图钉图标随置顶状态变色（灰 -> 主题蓝紫）
        self.pin_btn.setIcon(pin_icon("#8B9CF8") if checked else pin_icon())
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)  # 便签窗口始终置顶
        self._schedule_save()

    # ---- 返回 ----
    def _on_back(self) -> None:
        """保存并返回：写库后关闭便签窗口（closeEvent 会再兜底保存一次）。"""
        self.save()
        self.close()

    # ---- 删除 ----
    def _on_delete(self) -> None:
        self.manager.delete(self.note.id)
        self.close()

    # ---- 保存 ----
    def _schedule_save(self) -> None:
        """防抖：停止并重启保存定时器，并给出"正在编辑"反馈。"""
        self._save_timer.stop()
        self._save_timer.start()
        self.meta_label.setText("正在编辑…")

    def save(self) -> None:
        """立即把界面内容写回数据库，并提示保存成功。"""
        self.manager.update(
            self.note.id,
            title=self.title_edit.text().strip(),
            content=self.text_edit.toPlainText(),
            color=self.note.color,
            pinned=self.pin_btn.isChecked(),
        )
        self.meta_label.setText(f"已保存 {datetime.now():%H:%M}")

    def _update_meta(self) -> None:
        """初始载入时显示数据库里的更新时间。"""
        self.meta_label.setText(f"更新于 {self.note.updated_at:%H:%M}" if self.note.updated_at else "")

    # ---- 拖拽移动 ----
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    # ---- 定位 ----
    def _position_near_cursor(self) -> None:
        """新便签出现在鼠标附近（避免与已有窗口完全重叠）。"""
        from PySide6.QtWidgets import QApplication

        screen = QApplication.primaryScreen().availableGeometry()
        pos = QCursor.pos()
        x = min(pos.x() - 40, screen.right() - self.width())
        y = min(pos.y() - 20, screen.bottom() - self.height())
        self.move(max(x, screen.left()), max(y, screen.top()))

    def closeEvent(self, event) -> None:  # noqa: ANN001
        """关闭前保存并通知管理面板。"""
        self.save()
        self.note_closed.emit(self.note.id)
        super().closeEvent(event)
