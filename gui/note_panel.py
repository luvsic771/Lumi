"""主窗口便签管理页：便签列表 + 新建入口。

点击列表项聚焦已打开的便签窗口；双击打开/新建编辑窗口。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.note_manager import NoteManager
from gui.sticky_note import StickyNoteWindow


class NotePanel(QWidget):
    """便签管理面板（主窗口「便签」页）。"""

    def __init__(self, manager: NoteManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.manager = manager
        self._windows: dict[int, StickyNoteWindow] = {}  # note_id -> 窗口
        self._build_ui()
        self.reload()

    # ---- UI ----
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("📝 便签")
        title.setObjectName("PageTitle")
        header.addWidget(title)
        header.addStretch(1)

        self.new_btn = QPushButton("＋ 新建便签")
        self.new_btn.setObjectName("PrimaryButton")
        self.new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_btn.clicked.connect(self._new_note)
        header.addWidget(self.new_btn)
        layout.addLayout(header)

        hint = QLabel("双击便签打开编辑；单击聚焦已打开的窗口")
        hint.setObjectName("PageHint")
        layout.addWidget(hint)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("NoteList")
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.list_widget, 1)

    # ---- 数据 ----
    def reload(self) -> None:
        """从数据库刷新列表。"""
        self.list_widget.clear()
        for note in self.manager.list_active():
            item = QListWidgetItem()
            preview = (note.content or "").replace("\n", " ")[:40]
            text = f"{note.title or '无标题'}"
            if preview:
                text += f"\n{preview}"
            item.setText(text)
            item.setData(Qt.ItemDataRole.UserRole, note.id)
            item.setToolTip(f"更新于 {note.updated_at:%Y-%m-%d %H:%M}")
            if note.pinned:
                item.setText(f"📌 {item.text()}")
            self.list_widget.addItem(item)

    def _note_id(self, item: QListWidgetItem) -> int:
        return int(item.data(Qt.ItemDataRole.UserRole))

    # ---- 交互 ----
    def _new_note(self) -> None:
        note = self.manager.create()
        self._open_note(note.id)
        self.reload()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        """单击：聚焦已打开的便签窗口。"""
        note_id = self._note_id(item)
        window = self._windows.get(note_id)
        if window is not None and window.isVisible():
            window.show()
            window.raise_()
            window.activateWindow()

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        """双击：打开或新建便签窗口。"""
        self._open_note(self._note_id(item))

    def _open_note(self, note_id: int) -> None:
        window = self._windows.get(note_id)
        if window is None:
            window = StickyNoteWindow(self.manager, note_id)
            window.note_closed.connect(self._on_note_closed)
            self._windows[note_id] = window
        window.show()
        window.raise_()
        window.activateWindow()

    def _on_note_closed(self, note_id: int) -> None:
        self._windows.pop(note_id, None)
        self.reload()
