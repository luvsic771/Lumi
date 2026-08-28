"""历史视图：按日期查看/编辑历史任务（主窗口「📚 历史」页）。

- 左侧：有任务的日期列表（``TaskManager.list_history_dates()``）；
- 右侧：选中日期的任务（``TaskManager.list_by_date()``）；
- 支持 查看 / 编辑 / 新增 / 删除 / 改状态 / 改备注，改动经
  ``TaskManager`` 持久化；
- 核心约束：**不跨日污染** —— 操作只针对当前选中 ``date`` 的任务，
  新建任务用 ``create(date=...)``，编辑通过 ``update(id, ...)``（不传 date
  即不改归属日）。

与真实模型解耦，便于用最小假 TaskManager 独立测试。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QSplitter,
)

from gui._compat import call_with_supported, is_task_completed, task_tags
from gui.task_dialog import TaskDialog

PRIORITY_LABELS = {1: "高", 2: "中", 3: "低"}


class HistoryTaskRow(QFrame):
    """历史任务行：完成勾选 + 标题 + 元信息 + 编辑/删除。"""

    toggled = Signal(int, bool)
    edit_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(self, task, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.task_id = task.id
        self.setObjectName("TaskItem")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)

        self.checkbox = QCheckBox()
        self.checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.checkbox.setChecked(is_task_completed(task))
        self.checkbox.toggled.connect(
            lambda checked: self.toggled.emit(self.task_id, checked)
        )
        layout.addWidget(self.checkbox)

        col = QVBoxLayout()
        col.setSpacing(2)
        self.title_label = QLabel(getattr(task, "title", ""))
        self.title_label.setObjectName("TaskTitle")
        col.addWidget(self.title_label)

        meta = [f"#{getattr(task, 'category', '默认')}"]
        prio = getattr(task, "priority", 2)
        meta.append(f"[{PRIORITY_LABELS.get(prio, '中')}]")
        status = getattr(task, "status", "")
        status_text = getattr(status, "value", status)
        meta.append(f"状态:{status_text}")
        tags = task_tags(task)
        if tags:
            meta.append(" ".join(f"#{t}" for t in tags))
        content = getattr(task, "content", "") or ""
        if content:
            meta.append(content.replace("\n", " ")[:20])
        self.meta_label = QLabel("  ·  ".join(meta))
        self.meta_label.setObjectName("TaskMeta")
        col.addWidget(self.meta_label)
        layout.addLayout(col, 1)

        self.edit_btn = QPushButton("✎")
        self.edit_btn.setObjectName("TaskActionButton")
        self.edit_btn.setToolTip("编辑")
        self.edit_btn.clicked.connect(lambda: self.edit_requested.emit(self.task_id))
        layout.addWidget(self.edit_btn)

        self.del_btn = QPushButton("✕")
        self.del_btn.setObjectName("TaskActionButton")
        self.del_btn.setToolTip("删除")
        self.del_btn.clicked.connect(lambda: self.delete_requested.emit(self.task_id))
        layout.addWidget(self.del_btn)

        if is_task_completed(task):
            self.title_label.setStyleSheet(
                "color: #5A6178; text-decoration: line-through;"
            )


class HistoryView(QWidget):
    """历史记录面板（左侧日期 / 右侧任务）。"""

    def __init__(self, task_manager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.manager = task_manager
        self.current_date: str | None = None
        self._build_ui()
        self.reload_dates()

    # ---- UI ----
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("📚 历史")
        title.setObjectName("PageTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.new_btn = QPushButton("＋ 新建任务")
        self.new_btn.setObjectName("PrimaryButton")
        self.new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_btn.clicked.connect(self._new_task)
        header.addWidget(self.new_btn)
        layout.addLayout(header)

        hint = QLabel("选择左侧日期查看/编辑该日任务；新增、编辑不会跨日期污染。")
        hint.setObjectName("PageHint")
        layout.addWidget(hint)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # 左：日期列表
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        date_head = QLabel("日期")
        date_head.setObjectName("CardTitle")
        ll.addWidget(date_head)
        self.date_list = QListWidget()
        self.date_list.setObjectName("NoteList")
        self.date_list.itemClicked.connect(self._on_date_clicked)
        self.date_list.currentItemChanged.connect(self._on_date_changed)
        ll.addWidget(self.date_list)
        splitter.addWidget(left)

        # 右：任务列表
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)
        rl.addWidget(QLabel("当日任务"))
        self.date_label = QLabel("请选择日期")
        self.date_label.setObjectName("CardHint")
        rl.addWidget(self.date_label)
        self.task_list = QListWidget()
        self.task_list.setObjectName("TaskList")
        self.task_list.setSpacing(6)
        rl.addWidget(self.task_list, 1)
        self.empty_label = QLabel("该日暂无任务")
        self.empty_label.setObjectName("PageHint")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setVisible(False)
        rl.addWidget(self.empty_label)
        splitter.addWidget(right)

        splitter.setSizes([220, 560])
        layout.addWidget(splitter, 1)

    # ---- 数据 ----
    def reload_dates(self) -> None:
        """刷新日期列表（保留当前选择）。"""
        current = self.current_date
        self.date_list.blockSignals(True)
        self.date_list.clear()
        try:
            dates = list(self.manager.list_history_dates(limit=30))
        except Exception:  # noqa: BLE001
            dates = []
        for d in dates:
            item = QListWidgetItem(d)
            item.setData(Qt.ItemDataRole.UserRole, d)
            self.date_list.addItem(item)
        # 恢复选择
        if current is not None:
            idx = self.date_list.findItems(current, Qt.MatchFlag.MatchExactly)
            if idx:
                self.date_list.setCurrentItem(idx[0])
            else:
                self.current_date = None
        self.date_list.blockSignals(False)
        if not dates and self.current_date is None:
            self.date_label.setText("暂无历史日期")
        self.reload_tasks()

    def _on_date_clicked(self, item: QListWidgetItem) -> None:
        self.current_date = item.data(Qt.ItemDataRole.UserRole)
        self.reload_tasks()

    def _on_date_changed(self, item, _prev) -> None:
        if item is None:
            return
        self.current_date = item.data(Qt.ItemDataRole.UserRole)
        self.reload_tasks()

    def reload_tasks(self) -> None:
        """按当前选中日期渲染任务。"""
        self.task_list.clear()
        if not self.current_date:
            self.empty_label.setVisible(False)
            self.task_list.setVisible(True)
            self.date_label.setText("请选择日期")
            return
        self.date_label.setText(self.current_date)
        try:
            tasks = list(self.manager.list_by_date(self.current_date))
        except Exception:  # noqa: BLE001
            tasks = []
        self._render_tasks(tasks)

    def _render_tasks(self, tasks: list) -> None:
        """渲染任务行。"""
        self.task_list.clear()
        for task in tasks:
            item = QListWidgetItem()
            row = HistoryTaskRow(task)
            row.toggled.connect(self._on_toggle)
            row.edit_requested.connect(self._edit_task)
            row.delete_requested.connect(self._delete_task)
            item.setSizeHint(row.sizeHint())
            self.task_list.addItem(item)
            self.task_list.setItemWidget(item, row)
        has = bool(tasks)
        self.task_list.setVisible(has)
        self.empty_label.setVisible(not has)

    # ---- 交互 ----
    def _on_toggle(self, task_id: int, completed: bool) -> None:
        try:
            if completed:
                self.manager.complete(task_id)
            else:
                self.manager.reopen(task_id)
        except Exception:  # noqa: BLE001
            pass
        self.reload_tasks()

    def _new_task(self) -> None:
        if not self.current_date:
            return
        dialog = TaskDialog(self)
        if dialog.exec():
            data = dialog.get_data()
            # 带 date 创建，确保归属当前选中日
            call_with_supported(
                self.manager.create,
                title=data["title"],
                content=data.get("content", ""),
                category=data.get("category", "默认"),
                priority=data.get("priority", 2),
                due_at=data.get("due_at"),
                remind_at=data.get("remind_at"),
                date=self.current_date,
            )
            self.reload_dates()

    def _edit_task(self, task_id: int) -> None:
        try:
            task = self.manager.get(task_id)
        except Exception:  # noqa: BLE001
            task = None
        if task is None:
            self.reload_tasks()
            return
        dialog = TaskDialog(self, task)
        if dialog.exec():
            try:
                # update 不传 date：不改变归属日，避免跨日污染
                self.manager.update(task_id, **dialog.get_data())
            except Exception:  # noqa: BLE001
                pass
            self.reload_tasks()

    def _delete_task(self, task_id: int) -> None:
        try:
            self.manager.delete(task_id)
        except Exception:  # noqa: BLE001
            pass
        self.reload_dates()
