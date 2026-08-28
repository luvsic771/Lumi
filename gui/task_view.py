"""任务视图：筛选工具栏 + 任务列表。

- 工具栏：新建任务 / 状态筛选 / 分类筛选 / 关键词搜索；
- 任务行：完成勾选、标题、分类、优先级徽章、截止时间（逾期标红）、编辑与删除；
- 双击任务行打开编辑对话框。
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.models import Task, TaskStatus
from core.task_manager import TaskManager
from gui._compat import call_with_supported, task_tags
from gui.history_view import HistoryView
from gui.task_dialog import TaskDialog

# (显示名, 过滤值)
STATUS_FILTERS = (
    ("全部", None),
    ("待办", TaskStatus.PENDING),
    ("进行中", TaskStatus.IN_PROGRESS),
    ("已完成", TaskStatus.COMPLETED),
)
PRIORITY_LABELS = {1: "高", 2: "中", 3: "低"}
PRIORITY_COLORS = {1: "#E5484D", 2: "#F5A623", 3: "#6B7388"}


class TaskListItem(QFrame):
    """单条任务行组件。"""

    toggled = Signal(int, bool)   # (task_id, completed)
    edit_requested = Signal(int)  # task_id
    delete_requested = Signal(int)

    def __init__(self, task: Task, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.task_id = task.id
        self.setObjectName("TaskItem")
        self._build_ui(task)
        self._apply_completed(task.status == TaskStatus.COMPLETED)

    def _build_ui(self, task: Task) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)

        # 完成勾选
        self.checkbox = QCheckBox()
        self.checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.checkbox.setChecked(task.status == TaskStatus.COMPLETED)
        self.checkbox.toggled.connect(
            lambda checked: self.toggled.emit(self.task_id, checked)
        )
        layout.addWidget(self.checkbox)

        # 文本区
        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.title_label = QLabel(task.title)
        self.title_label.setObjectName("TaskTitle")
        text_col.addWidget(self.title_label)

        meta_parts = [f"{task.category}"]
        # 优先级徽章
        prio = task.priority if task.priority in PRIORITY_LABELS else 2
        meta_parts.append(f"[{PRIORITY_LABELS[prio]}]")
        # 截止时间（逾期标红）
        if task.due_at:
            fmt = "%m-%d %H:%M"
            due_text = f"截止 {task.due_at:{fmt}}"
            meta_parts.append(due_text)
        self.meta_label = QLabel("  ·  ".join(meta_parts))
        self.meta_label.setObjectName("TaskMeta")
        if task.due_at and task.due_at < datetime.now() and task.status != TaskStatus.COMPLETED:
            self.meta_label.setStyleSheet("color: #E5484D;")
        text_col.addWidget(self.meta_label)

        # 标签显示（V2：tags 逗号分隔）
        tags = task_tags(task)
        if tags:
            tags_label = QLabel("  ".join(f"#{t}" for t in tags))
            tags_label.setObjectName("TagChip")
            text_col.addWidget(tags_label)
        layout.addLayout(text_col, 1)

        # 操作按钮
        edit_btn = QPushButton("✎")
        edit_btn.setObjectName("TaskActionButton")
        edit_btn.setToolTip("编辑")
        edit_btn.clicked.connect(lambda: self.edit_requested.emit(self.task_id))
        layout.addWidget(edit_btn)

        del_btn = QPushButton("✕")
        del_btn.setObjectName("TaskActionButton")
        del_btn.setToolTip("删除")
        del_btn.clicked.connect(lambda: self.delete_requested.emit(self.task_id))
        layout.addWidget(del_btn)

    def _apply_completed(self, completed: bool) -> None:
        """完成态样式：标题划线置灰。"""
        if completed:
            self.title_label.setStyleSheet("color: #5A6178; text-decoration: line-through;")
        else:
            self.title_label.setStyleSheet("")


class TaskView(QWidget):
    """任务管理面板（主窗口「任务」页）。"""

    def __init__(
        self,
        manager: TaskManager,
        goal_manager=None,  # noqa: ANN001  # GoalManager（关联目标下拉用）
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self.goal_manager = goal_manager
        self._build_ui()
        self.reload()

    # ---- UI ----
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 16)
        layout.setSpacing(10)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("TabWidget")
        layout.addWidget(self.tabs)

        # ---- Tab 0: 任务列表 ----
        task_page = QWidget()
        task_layout = QVBoxLayout(task_page)
        task_layout.setContentsMargins(0, 8, 0, 0)
        task_layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("✅ 任务")
        title.setObjectName("PageTitle")
        header.addWidget(title)
        header.addStretch(1)

        self.refresh_btn = QPushButton("↻ 刷新")
        self.refresh_btn.setObjectName("PopupButton")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setToolTip("手动刷新任务列表（AI 等外部创建的任务会自动刷新）")
        self.refresh_btn.clicked.connect(self.reload)
        header.addWidget(self.refresh_btn)

        self.new_btn = QPushButton("＋ 新建任务")
        self.new_btn.setObjectName("PrimaryButton")
        self.new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_btn.clicked.connect(self._new_task)
        header.addWidget(self.new_btn)
        task_layout.addLayout(header)

        # 筛选工具栏
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.status_combo = QComboBox()
        self.status_combo.setObjectName("FilterCombo")
        for label, _ in STATUS_FILTERS:
            self.status_combo.addItem(label)
        self.status_combo.currentIndexChanged.connect(lambda _i: self.reload())
        toolbar.addWidget(self.status_combo)

        self.tag_combo = QComboBox()
        self.tag_combo.setObjectName("FilterCombo")
        self.tag_combo.currentIndexChanged.connect(lambda _i: self.reload())
        toolbar.addWidget(self.tag_combo)

        self.category_combo = QComboBox()
        self.category_combo.setObjectName("FilterCombo")
        self.category_combo.currentIndexChanged.connect(lambda _i: self.reload())
        toolbar.addWidget(self.category_combo)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("SearchEdit")
        self.search_edit.setPlaceholderText("搜索标题或内容…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(lambda _t: self.reload())
        toolbar.addWidget(self.search_edit, 1)
        task_layout.addLayout(toolbar)

        # 任务列表
        self.list_widget = QListWidget()
        self.list_widget.setObjectName("TaskList")
        self.list_widget.setSpacing(6)
        task_layout.addWidget(self.list_widget, 1)

        self.empty_label = QLabel("暂无任务，点击右上角「新建任务」开始")
        self.empty_label.setObjectName("PageHint")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        task_layout.addWidget(self.empty_label)

        self.tabs.addTab(task_page, "📋 任务")

        # ---- Tab 1: 历史记录 ----
        self.history_view = HistoryView(self.manager)
        self.tabs.addTab(self.history_view, "📚 历史")

    # ---- 数据 ----
    def _current_status(self) -> TaskStatus | None:
        return STATUS_FILTERS[self.status_combo.currentIndex()][1]

    def _current_category(self) -> str | None:
        text = self.category_combo.currentText()
        return None if text in ("", "全部分类") else text

    def _current_tag(self) -> str | None:
        """当前选中的标签过滤值（"全部标签" 返回 None）。"""
        text = self.tag_combo.currentText()
        return None if text in ("", "全部标签") else text

    def _refresh_tag_options(self) -> None:
        """刷新标签下拉（保留当前选择）；数据来自 manager.list()。"""
        current = self.tag_combo.currentText()
        tags: set[str] = set()
        try:
            for task in self.manager.list():
                tags.update(task_tags(task))
        except Exception:  # noqa: BLE001  # 假 service 可能缺省
            tags = set()
        self.tag_combo.blockSignals(True)
        self.tag_combo.clear()
        self.tag_combo.addItem("全部标签")
        self.tag_combo.addItems(sorted(tags))
        idx = self.tag_combo.findText(current)
        if idx >= 0:
            self.tag_combo.setCurrentIndex(idx)
        self.tag_combo.blockSignals(False)

    def _refresh_category_options(self) -> None:
        """刷新分类下拉（保留当前选择）。"""
        current = self.category_combo.currentText()
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItem("全部分类")
        self.category_combo.addItems(self.manager.categories())
        idx = self.category_combo.findText(current)
        if idx >= 0:
            self.category_combo.setCurrentIndex(idx)
        self.category_combo.blockSignals(False)

    def reload(self) -> None:
        """按当前筛选条件刷新列表。"""
        self._refresh_category_options()
        self._refresh_tag_options()
        keyword = self.search_edit.text().strip() or None
        # 用 call_with_supported 兼容新旧 list 签名（tags 为 V2 新增）
        tasks = call_with_supported(
            self.manager.list,
            status=self._current_status(),
            category=self._current_category(),
            keyword=keyword,
            tags=self._current_tag(),
        )

        self.list_widget.clear()
        for task in tasks:
            item = QListWidgetItem()
            row = TaskListItem(task)
            row.toggled.connect(self._on_toggle)
            row.edit_requested.connect(self._edit_task)
            row.delete_requested.connect(self._delete_task)
            item.setSizeHint(row.sizeHint())
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, row)

        has_tasks = bool(tasks)
        self.list_widget.setVisible(has_tasks)
        self.empty_label.setVisible(not has_tasks)

    # ---- 交互 ----
    def _on_toggle(self, task_id: int, completed: bool) -> None:
        if completed:
            self.manager.complete(task_id)
        else:
            self.manager.reopen(task_id)
        self.reload()

    def _new_task(self) -> None:
        dialog = TaskDialog(self, goal_manager=self.goal_manager)
        if dialog.exec():
            self.manager.create(**dialog.get_data())
            self.reload()

    def _edit_task(self, task_id: int) -> None:
        task = self.manager.get(task_id)
        if task is None:
            self.reload()
            return
        dialog = TaskDialog(self, task, goal_manager=self.goal_manager)
        if dialog.exec():
            self.manager.update(task_id, **dialog.get_data())
            self.reload()

    def _delete_task(self, task_id: int) -> None:
        self.manager.delete(task_id)
        self.reload()
