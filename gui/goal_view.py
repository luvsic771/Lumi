"""规划视图：目标管理页（主窗口「🎯 规划」页）。

- 按 年 / 月 / 周 分组展示目标（``GoalManager.list()`` / ``tree()``）；
- 每目标显示：名称、类型徽章、状态标签、进度条（0-100 可手动改）、截止；
- 支持 新增 / 编辑 / 删除 / 进度 / 状态 管理，全部经 GoalManager 持久化；
- 编辑走 ``GoalDialog``（标题/描述/类型/开始/截止/进度）。

与真实模型解耦：只用契约方法，目标字段用 getattr 安全读取，
便于用最小假 GoalManager 独立测试（见 tests/test_goal_view.py）。
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
    QFrame,
)

# 目标类型（存储值 -> 显示名）
TYPE_LABELS = {"year": "年度", "month": "月度", "week": "周度"}
TYPE_VALUES = (("年", "year"), ("月", "month"), ("周", "week"))
# 目标状态合法值
GOAL_STATUSES = ("未开始", "进行中", "已完成", "已暂停", "已取消")
TYPE_BADGE_COLORS = {"year": "#F5A623", "month": "#4A6CF7", "week": "#6C5CE7"}


class GoalDialog(QDialog):
    """目标新建/编辑对话框（goal=None 为新建）。"""

    def __init__(self, parent: QWidget | None = None, goal=None) -> None:
        super().__init__(parent)
        self.goal = goal
        self.setWindowTitle("编辑目标" if goal else "新增目标")
        self.setMinimumWidth(440)
        self._build_ui()
        if goal is not None:
            self._load(goal)

    def _build_ui(self) -> None:
        self.lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("目标名称（必填）")
        form.addRow("名称", self.name_edit)

        self.desc_edit = QPlainTextEdit()
        self.desc_edit.setPlaceholderText("目标描述（可选）")
        self.desc_edit.setFixedHeight(72)
        form.addRow("描述", self.desc_edit)

        self.type_combo = QComboBox()
        for label, value in TYPE_VALUES:
            self.type_combo.addItem(label, value)
        form.addRow("类型", self.type_combo)

        # 开始日期（默认关闭）
        self.start_check = QCheckBox("设置开始")
        self.start_edit = QDateEdit()
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_edit.setDate(QDate.currentDate())
        self.start_edit.setEnabled(False)
        self.start_check.toggled.connect(self.start_edit.setEnabled)
        start_row = QHBoxLayout()
        start_row.addWidget(self.start_check)
        start_row.addWidget(self.start_edit, 1)
        form.addRow("开始", start_row)

        # 截止日期（默认关闭）
        self.deadline_check = QCheckBox("设置截止")
        self.deadline_edit = QDateEdit()
        self.deadline_edit.setCalendarPopup(True)
        self.deadline_edit.setDisplayFormat("yyyy-MM-dd")
        self.deadline_edit.setDate(QDate.currentDate())
        self.deadline_edit.setEnabled(False)
        self.deadline_check.toggled.connect(self.deadline_edit.setEnabled)
        deadline_row = QHBoxLayout()
        deadline_row.addWidget(self.deadline_check)
        deadline_row.addWidget(self.deadline_edit, 1)
        form.addRow("截止", deadline_row)

        self.progress_spin = QSpinBox()
        self.progress_spin.setRange(0, 100)
        self.progress_spin.setSuffix(" %")
        form.addRow("进度", self.progress_spin)

        # V2.1 进度模式：auto(任务完成率) / manual(手动)
        self.progress_mode_combo = QComboBox()
        self.progress_mode_combo.addItem("自动（按关联任务完成率）", "auto")
        self.progress_mode_combo.addItem("手动", "manual")
        form.addRow("进度模式", self.progress_mode_combo)

        self.lay.addLayout(form)

        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.button_box.button(QDialogButtonBox.StandardButton.Ok).setText("保存")
        self.button_box.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.button_box.accepted.connect(self._on_accept)
        self.button_box.rejected.connect(self.reject)
        self.lay.addWidget(self.button_box)

    def _load(self, goal) -> None:
        """编辑模式：填充现有数据。"""
        self.name_edit.setText(getattr(goal, "name", ""))
        self.desc_edit.setPlainText(getattr(goal, "description", "") or "")
        idx = self.type_combo.findData(getattr(goal, "type", "week"))
        if idx >= 0:
            self.type_combo.setCurrentIndex(idx)
        start = getattr(goal, "start_at", None)
        if start:
            self.start_check.setChecked(True)
            self.start_edit.setDate(QDate(start.year, start.month, start.day))
        deadline = getattr(goal, "deadline", None)
        if deadline:
            self.deadline_check.setChecked(True)
            self.deadline_edit.setDate(QDate(deadline.year, deadline.month, deadline.day))
        self.progress_spin.setValue(int(getattr(goal, "progress", 0) or 0))
        mode = getattr(goal, "progress_mode", "auto")
        midx = self.progress_mode_combo.findData(mode)
        self.progress_mode_combo.setCurrentIndex(max(0, midx))

    def _on_accept(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "提示", "目标名称不能为空")
            return
        self.accept()

    def _date_or_none(self, check: QCheckBox, edit: QDateEdit) -> datetime | None:
        """勾选返回 datetime，否则 None。"""
        if not check.isChecked():
            return None
        d = edit.date()
        return datetime(d.year(), d.month(), d.day())

    def get_data(self) -> dict:
        """返回表单数据（供创建/更新使用）。"""
        return {
            "name": self.name_edit.text().strip(),
            "description": self.desc_edit.toPlainText(),
            "type": self.type_combo.currentData(),
            "start_at": self._date_or_none(self.start_check, self.start_edit),
            "deadline": self._date_or_none(self.deadline_check, self.deadline_edit),
            "progress": self.progress_spin.value(),
            "progress_mode": self.progress_mode_combo.currentData(),
        }


class GoalCard(QFrame):
    """单条目标卡片：名称/类型徽章/状态/进度/截止 + 操作按钮。"""

    edit_requested = Signal(int)
    delete_requested = Signal(int)
    progress_changed = Signal(int, int)  # (goal_id, value)
    status_changed = Signal(int, str)  # (goal_id, status)

    def __init__(self, goal, depth: int = 0, progress: int | None = None,
                 progress_mode: str = "manual", progress_meta: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.goal_id = goal.id
        self.depth = depth
        self._progress = progress if progress is not None else int(getattr(goal, "progress", 0) or 0)
        self._mode = progress_mode if progress_mode in ("auto", "manual") else "manual"
        self._progress_meta = progress_meta
        self.setObjectName("Card")
        self._build_ui(goal)

    def _build_ui(self, goal) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        if self.depth:
            lay.setContentsMargins(24, 12, 14, 12)

        # 第一行：名称 + 进度模式徽章 + 类型徽章 + 状态 + 编辑/删除
        head = QHBoxLayout()
        head.setSpacing(8)
        self.name_label = QLabel(getattr(goal, "name", ""))
        self.name_label.setObjectName("TaskTitle")
        head.addWidget(self.name_label)

        # V2.1 进度模式徽章：自动(绿) / 手动(蓝紫)
        self.mode_badge = QLabel("自动" if self._mode == "auto" else "手动")
        self.mode_badge.setObjectName("GoalTypeBadge")
        mode_color = "#4ADE80" if self._mode == "auto" else "#7C8CF8"
        self.mode_badge.setStyleSheet(f"color: {mode_color};")
        head.addWidget(self.mode_badge)

        gtype = getattr(goal, "type", "week")
        badge = QLabel(TYPE_LABELS.get(gtype, gtype))
        badge.setObjectName("GoalTypeBadge")
        if gtype in TYPE_BADGE_COLORS:
            badge.setStyleSheet(f"color: {TYPE_BADGE_COLORS[gtype]};")
        head.addWidget(badge)

        self.status_combo = QComboBox()
        self.status_combo.setObjectName("FilterCombo")
        self.status_combo.addItems(GOAL_STATUSES)
        idx = GOAL_STATUSES.index(getattr(goal, "status", "未开始"))
        self.status_combo.setCurrentIndex(idx)
        self.status_combo.currentIndexChanged.connect(
            lambda i: self.status_changed.emit(self.goal_id, GOAL_STATUSES[i])
        )
        head.addWidget(self.status_combo)

        head.addStretch(1)
        self.edit_btn = QPushButton("✎")
        self.edit_btn.setObjectName("TaskActionButton")
        self.edit_btn.setToolTip("编辑")
        self.edit_btn.clicked.connect(lambda: self.edit_requested.emit(self.goal_id))
        head.addWidget(self.edit_btn)
        self.del_btn = QPushButton("✕")
        self.del_btn.setObjectName("TaskActionButton")
        self.del_btn.setToolTip("删除")
        self.del_btn.clicked.connect(lambda: self.delete_requested.emit(self.goal_id))
        head.addWidget(self.del_btn)
        lay.addLayout(head)

        # 第二行：进度条 + 进度值（auto 模式禁用手动输入，进度由任务完成率计算）
        mid = QHBoxLayout()
        mid.setSpacing(8)
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("ProgressBar")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(self._progress)
        mid.addWidget(self.progress_bar, 1)
        self.progress_spin = QSpinBox()
        self.progress_spin.setRange(0, 100)
        self.progress_spin.setSuffix("%")
        self.progress_spin.setValue(self._progress)
        if self._mode == "auto":
            self.progress_spin.setEnabled(False)  # 自动进度不可手改
            self.progress_spin.setToolTip("自动进度：由关联任务完成情况计算")
        else:
            self.progress_spin.setToolTip("手动进度：由你自行调整")
        self.progress_spin.valueChanged.connect(
            lambda v: self._on_progress_input(v)
        )
        mid.addWidget(self.progress_spin)
        lay.addLayout(mid)

        # 第三行：进度说明（自动=任务 x/y 项）+ 截止 + 描述摘录
        deadline = getattr(goal, "deadline", None)
        desc_parts = []
        if self._mode == "auto":
            desc_parts.append(self._progress_meta or "未关联任务")
        if deadline:
            desc_parts.append(f"截止 {deadline:%Y-%m-%d}")
        desc = getattr(goal, "description", "") or ""
        if desc:
            desc_parts.append(desc.replace("\n", " ")[:24])
        self.meta_label = QLabel("  ·  ".join(desc_parts) or "无期限")
        self.meta_label.setObjectName("TaskMeta")
        lay.addWidget(self.meta_label)

    def _on_progress_input(self, value: int) -> None:
        """进度值变化：同步滑块/进度条并上报（auto 模式已禁用不会触发）。"""
        self.progress_bar.setValue(value)
        self.progress_changed.emit(self.goal_id, value)


class GoalView(QWidget):
    """目标规划面板。"""

    def __init__(self, goal_manager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.goal_manager = goal_manager
        self.goal_cards: list[GoalCard] = []
        self._build_ui()
        self.reload()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 12, 20, 16)
        outer.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("🎯 规划")
        title.setObjectName("PageTitle")
        header.addWidget(title)
        header.addStretch(1)

        self.new_btn = QPushButton("＋ 新增目标")
        self.new_btn.setObjectName("PrimaryButton")
        self.new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_btn.clicked.connect(self._new_goal)
        header.addWidget(self.new_btn)
        outer.addLayout(header)

        # 筛选工具栏
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.type_combo = QComboBox()
        self.type_combo.setObjectName("FilterCombo")
        self.type_combo.addItem("全部类型", None)
        for label, value in TYPE_VALUES:
            self.type_combo.addItem(f"{label}度" if value != "week" else "周度", value)
        self.type_combo.currentIndexChanged.connect(lambda _i: self.reload())
        toolbar.addWidget(self.type_combo)

        self.status_combo = QComboBox()
        self.status_combo.setObjectName("FilterCombo")
        self.status_combo.addItem("全部状态", None)
        for s in GOAL_STATUSES:
            self.status_combo.addItem(s, s)
        self.status_combo.currentIndexChanged.connect(lambda _i: self.reload())
        toolbar.addWidget(self.status_combo)
        toolbar.addStretch(1)
        outer.addLayout(toolbar)

        # 滚动容器
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        self.container_layout = QVBoxLayout(container)
        self.container_layout.setContentsMargins(0, 0, 0, 0)
        self.container_layout.setSpacing(10)
        self.container_layout.addStretch(1)
        self.scroll.setWidget(container)
        outer.addWidget(self.scroll, 1)

    @staticmethod
    def _clear(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    # ---- 数据 ----
    def _collect_goals(self) -> list[tuple[object, int]]:
        """收集 (goal, depth) 列表，按 id 去重 + 层级深度计算 + 筛选。

        深度依据 parent_goal_id 链（真实 Goal 具备）；若某个目标仅出现在
        tree() 而 list() 未返回（极少见），一并纳入避免遗漏。
        """
        tree = {}
        try:
            tree = self.goal_manager.tree() or {}
        except Exception:  # noqa: BLE001
            tree = {}
        all_goals = []
        try:
            all_goals = list(self.goal_manager.list())
        except Exception:  # noqa: BLE001
            all_goals = []

        seen = {getattr(g, "id", id(g)) for g in all_goals}
        for goal in tree.keys():
            gid = getattr(goal, "id", id(goal))
            if gid not in seen:
                all_goals.append(goal)
                seen.add(gid)
        for children in tree.values():
            for c in children or []:
                cid = getattr(c, "id", id(c))
                if cid not in seen:
                    all_goals.append(c)
                    seen.add(cid)

        by_id = {getattr(g, "id", id(g)): g for g in all_goals}
        items = [(g, self._goal_depth(g, by_id)) for g in all_goals]

        type_f = self.type_combo.currentData()
        status_f = self.status_combo.currentData()
        result: list[tuple[object, int]] = []
        for g, depth in items:
            if type_f and getattr(g, "type", None) != type_f:
                continue
            if status_f and getattr(g, "status", None) != status_f:
                continue
            result.append((g, depth))
        # 年 > 月 > 周 排序
        order = {"year": 0, "month": 1, "week": 2}
        result.sort(key=lambda e: order.get(getattr(e[0], "type", "week"), 3))
        return result

    @staticmethod
    def _goal_depth(goal: object, by_id: dict) -> int:
        """沿 parent_goal_id 链向上统计层级深度（根=0）。"""
        depth = 0
        cur = goal
        seen: set[int] = set()
        while True:
            gid = getattr(cur, "id", id(cur))
            if gid in seen:
                break
            seen.add(gid)
            pid = getattr(cur, "parent_goal_id", None)
            if pid is None:
                break
            parent = by_id.get(pid)
            if parent is None:
                break
            depth += 1
            cur = parent
        return depth

    def reload(self) -> None:
        """刷新目标列表。"""
        self._clear(self.container_layout)
        self.goal_cards = []
        items = self._collect_goals()
        if not items:
            hint = QLabel("暂无目标，点击右上角「新增目标」开始规划")
            hint.setObjectName("PageHint")
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.container_layout.addWidget(hint)
        else:
            for goal, depth in items:
                # V2.1：按进度模式计算展示值（auto=任务完成率 / manual=存储值）
                try:
                    eff = self.goal_manager.effective_progress(goal.id)
                    done, total = self.goal_manager.auto_progress(goal.id)
                except Exception:  # noqa: BLE001  # 假 service 缺省
                    eff = int(getattr(goal, "progress", 0) or 0)
                    done, total = (0, 0)
                mode = getattr(goal, "progress_mode", "manual")
                meta = ""
                if mode == "auto":
                    meta = f"已完成 {done}/{total} 项" if total else "未关联任务"
                card = GoalCard(goal, depth=depth, progress=eff,
                                progress_mode=mode, progress_meta=meta)
                card.edit_requested.connect(self._edit_goal)
                card.delete_requested.connect(self._delete_goal)
                card.progress_changed.connect(self._on_progress)
                card.status_changed.connect(self._on_status)
                self.goal_cards.append(card)
                self.container_layout.addWidget(card)
        self.container_layout.addStretch(1)

    # ---- 交互 ----
    def _new_goal(self) -> None:
        dialog = GoalDialog(self)
        if dialog.exec():
            data = dialog.get_data()
            self._create_goal(data)
            self.reload()

    def _create_goal(self, data: dict):
        from gui._compat import call_with_supported  # 局部导入避免循环

        try:
            call_with_supported(
                self.goal_manager.create,
                name=data["name"],
                description=data.get("description", ""),
                type=data.get("type", "week"),
                start_at=data.get("start_at"),
                deadline=data.get("deadline"),
            )
        except Exception:  # noqa: BLE001
            # 假 service 可能简化签名：退化为仅传必填
            try:
                self.goal_manager.create(name=data["name"], type=data.get("type", "week"))
            except Exception:  # noqa: BLE001
                pass

    def _edit_goal(self, goal_id: int) -> None:
        goal = self._get_goal(goal_id)
        if goal is None:
            self.reload()
            return
        dialog = GoalDialog(self, goal)
        if dialog.exec():
            data = dialog.get_data()
            try:
                self.goal_manager.update(goal_id, **data)
            except Exception:  # noqa: BLE001
                pass
            self.reload()

    def _delete_goal(self, goal_id: int) -> None:
        try:
            self.goal_manager.delete(goal_id)
        except Exception:  # noqa: BLE001
            pass
        self.reload()

    def _on_progress(self, goal_id: int, value: int) -> None:
        try:
            self.goal_manager.set_progress(goal_id, value)
        except Exception:  # noqa: BLE001
            pass

    def _on_status(self, goal_id: int, status: str) -> None:
        try:
            self.goal_manager.set_status(goal_id, status)
        except Exception:  # noqa: BLE001
            pass
        self.reload()

    def _get_goal(self, goal_id: int):
        try:
            return self.goal_manager.get(goal_id)
        except Exception:  # noqa: BLE001
            return None
