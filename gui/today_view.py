"""今日视图：每日工作台（主窗口「🏠 今日」页）。

聚合展示当日数据，全部由传入的 service 对象驱动：

- 当前日期（``DayManager.today()``）；
- 今日任务列表（``TaskManager.list_today()``）与完成率；
- 今日重点（priority=1 的未完成任务）；
- 番茄钟状态与今日专注分钟（``FocusManager.today_stats()``）；
- 今日便签（``NoteManager.list_active()`` 按创建日过滤）；
- 进行中目标进度（``GoalManager.tree()``）。

与真实 DB / 模型解耦：只调用契约中声明的方法，任务状态用字符串值判断，
便于用最小假 service 独立测试（见 tests/test_today_view.py）。
"""
from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gui._compat import is_task_active, is_task_completed

# 星期中文映射
_WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
PRIORITY_LABELS = {1: "高", 2: "中", 3: "低"}


class TodayTaskRow(QFrame):
    """单条今日任务行：完成勾选 + 标题 + 优先级 + 标签。"""

    toggled = Signal(int, bool)  # (task_id, completed)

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

        meta_parts = [f"#{getattr(task, 'category', '默认')}"]
        prio = getattr(task, "priority", 2)
        meta_parts.append(f"[{PRIORITY_LABELS.get(prio, '中')}]")
        tags = getattr(task, "tags", "") or ""
        if isinstance(tags, str) and tags.strip():
            meta_parts.append(" ".join(f"#{t.strip()}" for t in tags.split(",") if t.strip()))
        self.meta_label = QLabel("  ·  ".join(meta_parts))
        self.meta_label.setObjectName("TaskMeta")
        col.addWidget(self.meta_label)
        layout.addLayout(col, 1)

        self.title_label.setStyleSheet(
            "color: #5A6178; text-decoration: line-through;"
            if is_task_completed(task)
            else ""
        )


class TodayView(QWidget):
    """今日工作台面板。"""

    def __init__(
        self,
        goal_manager,
        day_manager,
        task_manager,
        focus_manager,
        note_manager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.goal_manager = goal_manager
        self.day_manager = day_manager
        self.task_manager = task_manager
        self.focus_manager = focus_manager
        self.note_manager = note_manager
        self._build_ui()
        self.reload()

    # ---- UI ----
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 12, 20, 16)
        outer.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("🏠 今日")
        title.setObjectName("PageTitle")
        header.addWidget(title)
        header.addStretch(1)

        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setObjectName("PopupButton")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.reload)
        header.addWidget(self.refresh_btn)
        outer.addLayout(header)

        # 滚动容器，避免内容超出高度
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setObjectName("ScrollArea")
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        container.setObjectName("ScrollContainer")
        self.cards_layout = QVBoxLayout(container)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(12)
        self.cards_layout.addStretch(1)
        self.scroll.setWidget(container)
        outer.addWidget(self.scroll, 1)

    @staticmethod
    def _clear(layout: QVBoxLayout) -> None:
        """清空布局（连同子控件，避免残留导致统计错乱）。"""
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    # ---- 卡片构建 ----
    def _make_card(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        """创建一张圆角卡片，返回卡片与其内容布局。"""
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(8)
        head = QLabel(title)
        head.setObjectName("CardTitle")
        card_layout.addWidget(head)
        return card, card_layout

    def _build_stats_card(self, layout: QVBoxLayout) -> None:
        """今日任务完成率卡片。"""
        self.date_label = QLabel(self._today_text())
        self.date_label.setObjectName("CardHint")
        layout.addWidget(self.date_label)

        row = QHBoxLayout()
        self.done_label = QLabel("0")
        self.done_label.setObjectName("StatValue")
        total_wrap = QVBoxLayout()
        total_wrap.addWidget(QLabel("已完成"))
        total_wrap.addWidget(self.done_label)
        row.addLayout(total_wrap)

        self.total_label = QLabel("0")
        self.total_label.setObjectName("StatValue")
        total_wrap2 = QVBoxLayout()
        total_wrap2.addWidget(QLabel("总数"))
        total_wrap2.addWidget(self.total_label)
        row.addLayout(total_wrap2)

        self.rate_label = QLabel("0%")
        self.rate_label.setObjectName("StatValue")
        rate_wrap = QVBoxLayout()
        rate_wrap.addWidget(QLabel("完成率"))
        rate_wrap.addWidget(self.rate_label)
        row.addLayout(rate_wrap)
        layout.addLayout(row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("ProgressBar")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 100)
        layout.addWidget(self.progress_bar)

    def _build_task_card(self, layout: QVBoxLayout) -> None:
        """今日任务列表卡片。"""
        self.today_list = QListWidget()
        self.today_list.setObjectName("TaskList")
        self.today_list.setSpacing(6)
        layout.addWidget(self.today_list)

    def _build_priority_card(self, layout: QVBoxLayout) -> None:
        """今日重点（高优先级未完成）卡片。"""
        self.priority_list = QListWidget()
        self.priority_list.setObjectName("TaskList")
        self.priority_list.setSpacing(6)
        layout.addWidget(self.priority_list)

    def _build_focus_card(self, layout: QVBoxLayout) -> None:
        """番茄钟状态卡片。"""
        self.focus_state_label = QLabel("空闲")
        self.focus_state_label.setObjectName("CardHint")
        self.focus_minutes_label = QLabel("0 分钟")
        self.focus_minutes_label.setObjectName("CardHint")
        self.focus_remaining_label = QLabel("—")
        self.focus_remaining_label.setObjectName("CardHint")
        self._focus_label("状态", self.focus_state_label, layout)
        self._focus_label("今日专注", self.focus_minutes_label, layout)
        self._focus_label("当前剩余", self.focus_remaining_label, layout)

    def _focus_label(self, name: str, label: QLabel, layout: QVBoxLayout) -> None:
        row = QHBoxLayout()
        name_lbl = QLabel(name)
        name_lbl.setObjectName("CardHint")
        row.addWidget(name_lbl)
        row.addWidget(label)
        row.addStretch(1)
        layout.addLayout(row)

    def _build_note_card(self, layout: QVBoxLayout) -> None:
        """今日便签列表卡片。"""
        self.note_list = QListWidget()
        self.note_list.setObjectName("NoteList")
        self.note_list.setSpacing(6)
        layout.addWidget(self.note_list)

    def _build_goal_card(self, layout: QVBoxLayout) -> None:
        """进行中目标进度卡片。"""
        self.goal_container = QVBoxLayout()
        self.goal_container.setSpacing(8)
        layout.addLayout(self.goal_container)

    # ---- 数据刷新 ----
    def _today_text(self) -> str:
        """返回"YYYY-MM-DD 星期X"标题。"""
        try:
            d = self.day_manager.today()
        except Exception:  # noqa: BLE001  # 假 service 可能尚未实现
            d = datetime.now().strftime("%Y-%m-%d")
        if isinstance(d, (date, datetime)):
            return f"{d:%Y-%m-%d} {_WEEKDAYS[d.weekday()]}"
        try:
            parsed = datetime.strptime(str(d), "%Y-%m-%d")
            return f"{d} {_WEEKDAYS[parsed.weekday()]}"
        except (ValueError, TypeError):
            return str(d)

    def reload(self) -> None:
        """刷新整页数据。"""
        self._clear(self.cards_layout)

        # 1) 完成率卡片
        card, cl = self._make_card("📋 今日任务概览")
        self.cards_layout.addWidget(card)
        self._build_stats_card(cl)

        # 2) 今日任务
        card2, cl2 = self._make_card("✅ 今日任务")
        self.cards_layout.addWidget(card2)
        self._build_task_card(cl2)

        # 3) 今日重点
        card3, cl3 = self._make_card("⭐ 今日重点")
        self.cards_layout.addWidget(card3)
        self._build_priority_card(cl3)

        # 4) 番茄钟
        card4, cl4 = self._make_card("🍅 番茄钟")
        self.cards_layout.addWidget(card4)
        self._build_focus_card(cl4)

        # 5) 便签
        card5, cl5 = self._make_card("📝 今日便签")
        self.cards_layout.addWidget(card5)
        self._build_note_card(cl5)

        # 6) 目标
        card6, cl6 = self._make_card("🎯 目标进度")
        self.cards_layout.addWidget(card6)
        self._build_goal_card(cl6)

        self.cards_layout.addStretch(1)

        self._load_tasks()
        self._load_priority()
        self._load_focus()
        self._load_notes()
        self._load_goals()

    def _today_tasks(self) -> list:
        """获取今日任务（兼容 list_today / list(date=today)）。"""
        try:
            return list(self.task_manager.list_today())
        except Exception:  # noqa: BLE001
            try:
                return list(self.task_manager.list(date=self.day_manager.today()))
            except Exception:  # noqa: BLE001
                return []

    def _load_tasks(self) -> None:
        """渲染今日任务列表与完成率。"""
        self.today_list.clear()
        tasks = self._today_tasks()
        done = sum(1 for t in tasks if is_task_completed(t))
        total = len(tasks)
        rate = int(done / total * 100) if total else 0

        self.done_label.setText(str(done))
        self.total_label.setText(str(total))
        self.rate_label.setText(f"{rate}%")
        self.progress_bar.setValue(rate)

        for task in tasks:
            item = QListWidgetItem()
            row = TodayTaskRow(task)
            row.toggled.connect(self._on_toggle)
            item.setSizeHint(row.sizeHint())
            self.today_list.addItem(item)
            self.today_list.setItemWidget(item, row)

    def _load_priority(self) -> None:
        """渲染今日重点（priority==1 且未完成）。"""
        self.priority_list.clear()
        for task in self._today_tasks():
            if getattr(task, "priority", 2) == 1 and is_task_active(task):
                item = QListWidgetItem()
                row = TodayTaskRow(task)
                row.toggled.connect(self._on_toggle)
                item.setSizeHint(row.sizeHint())
                self.priority_list.addItem(item)
                self.priority_list.setItemWidget(item, row)

    def _load_focus(self) -> None:
        """渲染番茄钟状态与今日专注分钟。"""
        try:
            stats = self.focus_manager.today_stats() or {}
        except Exception:  # noqa: BLE001
            stats = {}
        minutes = stats.get("minutes", 0)
        count = stats.get("count", 0)
        self.focus_minutes_label.setText(f"{minutes} 分钟（{count} 次）")

        self.focus_state_label.setText(self._focus_state_text())
        self.focus_remaining_label.setText(self._focus_remaining_text())

    def _focus_state_text(self) -> str:
        """当前番茄钟状态（空闲/专注中/暂停）。"""
        try:
            running = bool(getattr(self.focus_manager, "is_running", False))
        except Exception:  # noqa: BLE001
            running = False
        return "专注中 🔥" if running else "空闲"

    def _focus_remaining_text(self) -> str:
        """当前会话剩余时间（依据内部会话对象估算，无则显示 —）。"""
        cur = getattr(self.focus_manager, "_current", None) if hasattr(
            self.focus_manager, "_current"
        ) else None
        if cur is None:
            return "—"
        try:
            duration = getattr(cur, "duration_min", 25) or 25
            start = getattr(cur, "start_at", None)
            if start is None:
                return "—"
            elapsed = (datetime.now() - start).total_seconds()
            remain = max(0, duration * 60 - int(elapsed))
            return f"{remain // 60:02d}:{remain % 60:02d}"
        except Exception:  # noqa: BLE001
            return "—"

    def _load_notes(self) -> None:
        """渲染今日创建的便签。"""
        self.note_list.clear()
        today_str = str(self._today_text())[:10]
        try:
            notes = list(self.note_manager.list_active())
        except Exception:  # noqa: BLE001
            notes = []
        for note in notes:
            created = getattr(note, "created_at", None)
            note_date = created.strftime("%Y-%m-%d") if created else ""
            if note_date != today_str:
                continue
            item = QListWidgetItem()
            preview = (getattr(note, "content", "") or "").replace("\n", " ")[:30]
            text = getattr(note, "title", "") or "无标题"
            if preview:
                text += f"\n{preview}"
            item.setText(text)
            item.setToolTip(str(created))
            self.note_list.addItem(item)

    def _load_goals(self) -> None:
        """渲染进行中目标及其进度（按 id 去重，含子目标缩进）。"""
        self._clear(self.goal_container)
        try:
            tree = self.goal_manager.tree() or {}
        except Exception:  # noqa: BLE001
            tree = {}
        # 收集所有进行中目标，按 id 去重，子目标缩进
        rows: list[tuple[object, bool]] = []
        seen: set[int] = set()

        def add(goal: object, indent: bool) -> None:
            gid = getattr(goal, "id", id(goal))
            if gid in seen:
                return
            seen.add(gid)
            rows.append((goal, indent))

        for goal, children in tree.items():
            if getattr(goal, "status", "进行中") == "进行中":
                add(goal, False)
            for child in children or []:
                if getattr(child, "status", "进行中") == "进行中":
                    add(child, True)

        if not rows:
            hint = QLabel("暂无进行中目标")
            hint.setObjectName("PageHint")
            self.goal_container.addWidget(hint)
            return
        for goal, indent in rows:
            self.goal_container.addWidget(self._goal_row(goal, indent=indent))

    def _goal_row(self, goal, indent: bool = False) -> QWidget:
        """单条目标进度行（名称 + 进度条 + 进度值）。"""
        row = QWidget()
        rl = QVBoxLayout(row)
        rl.setContentsMargins(0, 2, 0, 2)
        rl.setSpacing(3)
        head = QHBoxLayout()
        name = QLabel(getattr(goal, "name", ""))
        name.setObjectName("TaskTitle")
        head.addWidget(name)
        head.addStretch(1)
        progress = int(getattr(goal, "progress", 0) or 0)
        pct = QLabel(f"{progress}%")
        pct.setObjectName("CardHint")
        head.addWidget(pct)
        rl.addLayout(head)
        bar = QProgressBar()
        bar.setObjectName("ProgressBar")
        bar.setTextVisible(False)
        bar.setRange(0, 100)
        bar.setValue(progress)
        rl.addWidget(bar)
        if indent:
            rl.setContentsMargins(24, 2, 0, 2)
        return row

    # ---- 交互 ----
    def _on_toggle(self, task_id: int, completed: bool) -> None:
        """勾选任务完成/重开。"""
        try:
            if completed:
                self.task_manager.complete(task_id)
            else:
                self.task_manager.reopen(task_id)
        except Exception:  # noqa: BLE001  # 假 service 缺省时静默
            pass
        self.reload()
