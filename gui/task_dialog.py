"""任务新建/编辑对话框。

- 标题必填校验；
- 截止时间 / 提醒时间默认不启用（勾选后生效）；
- 分类可下拉选择或输入新值；优先级 高/中/低。
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.models import Task
from core.task_manager import CATEGORY_PRESETS

# (显示名, 存储值)
PRIORITY_OPTIONS = (("高", 1), ("中", 2), ("低", 3))


class TaskDialog(QDialog):
    """新建（task=None）或编辑（task=对象）任务。"""

    def __init__(self, parent: QWidget | None = None, task: Task | None = None) -> None:
        super().__init__(parent)
        self.task = task
        self.setWindowTitle("编辑任务" if task else "新建任务")
        self.setMinimumWidth(440)
        self._build_ui()
        if task:
            self._load(task)

    # ---- UI ----
    def _build_ui(self) -> None:
        form = QFormLayout()
        form.setSpacing(10)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("任务标题（必填）")
        form.addRow("标题", self.title_edit)

        self.content_edit = QPlainTextEdit()
        self.content_edit.setPlaceholderText("任务内容（可选）")
        self.content_edit.setFixedHeight(80)
        form.addRow("内容", self.content_edit)

        self.category_combo = QComboBox()
        self.category_combo.setEditable(True)
        self.category_combo.addItems(list(CATEGORY_PRESETS))
        form.addRow("分类", self.category_combo)

        self.priority_combo = QComboBox()
        for label, _ in PRIORITY_OPTIONS:
            self.priority_combo.addItem(label)
        form.addRow("优先级", self.priority_combo)

        # 截止时间（默认关闭）
        self.due_check = QCheckBox("设置截止时间")
        self.due_edit = QDateTimeEdit()
        self.due_edit.setCalendarPopup(True)
        self.due_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.due_edit.setDateTime(datetime.now().replace(minute=0, second=0, microsecond=0))
        self.due_edit.setEnabled(False)
        self.due_check.toggled.connect(self.due_edit.setEnabled)
        due_row = QHBoxLayout()
        due_row.addWidget(self.due_check)
        due_row.addWidget(self.due_edit, 1)
        form.addRow("截止", due_row)

        # 提醒时间（默认关闭）
        self.remind_check = QCheckBox("设置提醒")
        self.remind_edit = QDateTimeEdit()
        self.remind_edit.setCalendarPopup(True)
        self.remind_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.remind_edit.setDateTime(datetime.now().replace(second=0, microsecond=0))
        self.remind_edit.setEnabled(False)
        self.remind_check.toggled.connect(self.remind_edit.setEnabled)
        remind_row = QHBoxLayout()
        remind_row.addWidget(self.remind_check)
        remind_row.addWidget(self.remind_edit, 1)
        form.addRow("提醒", remind_row)

        layout = QVBoxLayout(self)
        layout.addLayout(form)

        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = self.button_box.button(QDialogButtonBox.StandardButton.Ok)
        ok_btn.setText("保存")
        self.button_box.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.button_box.accepted.connect(self._on_accept)
        self.button_box.rejected.connect(self.reject)
        layout.addWidget(self.button_box)

    def _load(self, task: Task) -> None:
        """编辑模式：填充现有数据。"""
        self.title_edit.setText(task.title)
        self.content_edit.setPlainText(task.content)

        idx = self.category_combo.findText(task.category)
        if idx >= 0:
            self.category_combo.setCurrentIndex(idx)
        else:
            self.category_combo.setCurrentText(task.category)

        for i, (_, value) in enumerate(PRIORITY_OPTIONS):
            if value == task.priority:
                self.priority_combo.setCurrentIndex(i)

        if task.due_at:
            self.due_check.setChecked(True)
            self.due_edit.setDateTime(task.due_at)
        if task.remind_at:
            self.remind_check.setChecked(True)
            self.remind_edit.setDateTime(task.remind_at)

    # ---- 校验与取值 ----
    def _on_accept(self) -> None:
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "提示", "任务标题不能为空")
            return
        self.accept()

    def get_data(self) -> dict:
        """返回表单数据（供创建/更新使用）。"""
        priority = PRIORITY_OPTIONS[self.priority_combo.currentIndex()][1]
        return {
            "title": self.title_edit.text().strip(),
            "content": self.content_edit.toPlainText(),
            "category": self.category_combo.currentText().strip() or "默认",
            "priority": priority,
            "due_at": self.due_edit.dateTime().toPython() if self.due_check.isChecked() else None,
            "remind_at": self.remind_edit.dateTime().toPython() if self.remind_check.isChecked() else None,
        }
