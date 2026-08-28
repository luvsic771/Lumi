"""今日视图：每日工作台（主窗口「🏠 今日」页）。

参考主流 AI 桌面助手视觉，重排为：
- 问候头（问候语 + 日期）；
- 统计卡行（今日完成/专注时间/番茄钟/今日重点/连续使用）；
- 双列网格（左：今日任务 + 今日重点 + 当前目标；右：当前专注 + 今日便签 + 今日计划）；
- 底部小贴士横幅。

全部数据由传入的 service 对象驱动；与真实 DB / 模型解耦，便于用假 service 测试
（见 tests/test_today_view.py，其中断言的控件属性名本文件均保留）。
"""
from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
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

from core.config import DEFAULT_TODAY_MODULES
from gui._compat import is_task_active, is_task_completed

# 星期中文映射
_WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
PRIORITY_LABELS = {1: "高", 2: "中", 3: "低"}
PRIORITY_OBJECT_NAMES = {1: "PrioHigh", 2: "PrioMed", 3: "PrioLow"}

# 今日页可自定义模块的中文标签（与 DEFAULT_TODAY_MODULES 一一对应）
TODAY_MODULE_LABELS = {
    "stats": "统计卡片（完成/专注/番茄/重点/连续）",
    "tasks": "今日任务",
    "highlights": "今日重点",
    "goals": "当前目标",
    "focus": "当前专注",
    "notes": "今日便签",
    "plan": "今日计划",
    "tip": "底部小贴士",
}

# 数据卡：{名称, 图标, 顶边/图标强调色}
_STAT_CARD_DEFS = (
    ("done", "今日完成", "✅", "#8B5CF6"),
    ("focus", "专注时间", "⏱", "#60A5FA"),
    ("pomo", "番茄钟", "🍅", "#34D399"),
    ("prio", "今日重点", "🚩", "#F87171"),
    ("streak", "连续使用", "📅", "#FBA03C"),
)


class FocusRing(QWidget):
    """大环形专注进度（自绘，紫荧光）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ratio = 0.0
        self._text = "00:00"
        self._caption = "聚焦中"
        self._accent = QColor("#8B5CF6")
        self.setFixedSize(158, 158)

    def set_progress(self, ratio: float, text: str, caption: str | None = None) -> None:
        self._ratio = max(0.0, min(1.0, ratio))
        self._text = text
        if caption is not None:
            self._caption = caption
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height())
        m = 14
        rect = self.rect().adjusted(m, m, -m, -m)
        pw = max(8, side // 18)
        # 背景环
        p.setPen(QPen(QColor("#242940"), pw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 0, 360 * 16)
        if self._ratio > 0:
            p.setPen(QPen(self._accent, pw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(rect, 90 * 16, int(-self._ratio * 360 * 16))
        # 中央时间
        font = QFont("Microsoft YaHei UI", 28)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#EDEFF7"))
        p.drawText(self.rect().adjusted(0, -8, 0, -8), Qt.AlignmentFlag.AlignCenter, self._text)
        # 中央小字
        f2 = QFont("Microsoft YaHei UI", 10)
        p.setFont(f2)
        p.setPen(QColor("#8A91A8"))
        p.drawText(self.rect().adjusted(0, 24, 0, 0), Qt.AlignmentFlag.AlignCenter, self._caption)
        p.end()


class TodayTaskRow(QFrame):
    """单条今日任务行：完成勾选 + 标题 + 优先级徽章 + 标签 + 编辑。"""

    toggled = Signal(int, bool)     # (task_id, completed)
    edit_requested = Signal(int)    # task_id（编辑入口）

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
        tags = getattr(task, "tags", "") or ""
        if isinstance(tags, str) and tags.strip():
            meta_parts.append(" ".join(f"#{t.strip()}" for t in tags.split(",") if t.strip()))
        self.meta_label = QLabel("  ·  ".join(meta_parts))
        self.meta_label.setObjectName("TaskMeta")
        col.addWidget(self.meta_label)
        layout.addLayout(col, 1)

        # 优先级彩色徽章
        prio = getattr(task, "priority", 2)
        if prio in PRIORITY_OBJECT_NAMES:
            badge = QLabel(PRIORITY_LABELS.get(prio, "中"))
            badge.setObjectName(PRIORITY_OBJECT_NAMES[prio])
            layout.addWidget(badge)

        # V2.1：编辑入口（小图标按钮，不喧宾夺主）
        self.edit_btn = QPushButton("✎")
        self.edit_btn.setObjectName("TaskActionButton")
        self.edit_btn.setToolTip("编辑此任务")
        self.edit_btn.setFixedSize(24, 22)
        self.edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_btn.clicked.connect(lambda: self.edit_requested.emit(self.task_id))
        layout.addWidget(self.edit_btn)

        self.title_label.setStyleSheet(
            "color: #4ADE80; text-decoration: line-through;"
            if is_task_completed(task)
            else ""
        )


class _TodayLayoutDialog(QDialog):
    """今日页布局自定义：勾选要显示的模块。"""

    def __init__(self, parent, modules: list[str]) -> None:
        super().__init__(parent)
        self.setWindowTitle("自定义今日页布局")
        self.setMinimumWidth(320)
        self._checks: dict[str, QCheckBox] = {}
        # QDialog 默认浅色背景，须显式深色 + 浅色文字（否则浅底白字不可见）
        self.setObjectName("TodayLayoutDialog")
        self.setStyleSheet(
            "QDialog#TodayLayoutDialog { background: #1E2230; }"
            "QDialog#TodayLayoutDialog QLabel { color: #9AA1B5; }"
            "QDialog#TodayLayoutDialog QCheckBox { color: #E8EAF2; }"
        )

        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        hint = QLabel("勾选要在「今日」页显示的模块，取消即隐藏：")
        hint.setObjectName("PageHint")
        layout.addWidget(hint)
        for mod in DEFAULT_TODAY_MODULES:
            cb = QCheckBox(TODAY_MODULE_LABELS.get(mod, mod))
            cb.setObjectName("SettingCheck")
            cb.setChecked(mod in modules)
            self._checks[mod] = cb
            layout.addWidget(cb)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.button(QDialogButtonBox.StandardButton.Ok).setText("保存")
        box.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def selected_modules(self) -> list[str]:
        """按标准顺序返回勾选模块。"""
        return [m for m in DEFAULT_TODAY_MODULES if self._checks[m].isChecked()]


class TodayView(QWidget):
    """今日工作台面板。"""

    def __init__(
        self,
        goal_manager,
        day_manager,
        task_manager,
        focus_manager,
        note_manager,
        config=None,   # noqa: ANN001  # Config（可选；提供时支持布局自定义持久化）
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.goal_manager = goal_manager
        self.day_manager = day_manager
        self.task_manager = task_manager
        self.focus_manager = focus_manager
        self.note_manager = note_manager
        self.config = config
        # 今日页显示的模块（布局自定义）
        if config is not None and getattr(config, "today", None) is not None:
            self._modules = list(getattr(config.today, "modules", None) or DEFAULT_TODAY_MODULES)
        else:
            self._modules = list(DEFAULT_TODAY_MODULES)
        self._build_ui()
        self.reload()

    # ---- UI ----
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 10, 16, 12)  # V2.1：紧凑（首屏可见）
        outer.setSpacing(8)

        # 问候头
        greet = QVBoxLayout()
        greet.setSpacing(2)
        greeting = QLabel("早上好，Lumi 陪你高效的一天！☀️")
        greeting.setObjectName("GreetingTitle")
        greet.addWidget(greeting)
        self.date_label = QLabel(self._today_text())
        self.date_label.setObjectName("GreetingDate")
        greet.addWidget(self.date_label)
        # 右侧刷新
        greet_row = QHBoxLayout()
        greet_row.addLayout(greet)
        greet_row.addStretch(1)
        self.refresh_btn = QPushButton("自定义布局")
        self.refresh_btn.setObjectName("PopupButton")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self._open_layout_dialog)
        self.refresh_btn.setToolTip("自定义今日页布局（勾选要显示的模块）")
        greet_row.addWidget(self.refresh_btn)
        outer.addLayout(greet_row)

        # 滚动容器
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setObjectName("ScrollArea")
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        container.setObjectName("ScrollContainer")
        self.cards_layout = QVBoxLayout(container)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(10)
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

    def _make_card(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        """创建一张圆角卡片，返回卡片与其内容布局。"""
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(8)
        head = QLabel(title)
        head.setObjectName("CardTitle")
        card_layout.addWidget(head)
        return card, card_layout

    # ---- 统计卡行 ----
    def _build_stat_cards(self, layout: QVBoxLayout) -> None:
        row = QHBoxLayout()
        row.setSpacing(10)
        # 1) 今日完成（保留测试依赖的 done/total/rate/progress_bar）
        card, cl = self._make_stat_card("今日完成", "✅", "#8B5CF6")
        self.done_label = QLabel("0")
        self.done_label.setObjectName("StatCardValue")
        cl.addWidget(self.done_label)
        sub = QLabel("已完成 / 总数")
        sub.setObjectName("StatCardHint")
        cl.addWidget(sub)
        self.rate_label = QLabel("0%")
        self.rate_label.setObjectName("StatCardHint")
        cl.addWidget(self.rate_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("ProgressBar")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 100)
        cl.addWidget(self.progress_bar)
        self.total_label = QLabel("0")
        self.total_label.hide()  # 保留属性名，不展示（完成率以 rate 展示）
        row.addWidget(card)

        # 2) 专注时间（V2.1：并入番茄钟次数，不再让番茄钟独占 KPI）
        card, cl = self._make_stat_card("专注时间", "⏱", "#60A5FA")
        self.focus_time_label = QLabel("0m")
        self.focus_time_label.setObjectName("StatCardValue")
        cl.addWidget(self.focus_time_label)
        self.focus_hint_label = QLabel("今日累计")
        self.focus_hint_label.setObjectName("StatCardHint")
        cl.addWidget(self.focus_hint_label)
        row.addWidget(card)

        # 3) 今日重点
        card, cl = self._make_stat_card("今日重点", "🚩", "#F87171")
        self.prio_count_label = QLabel("0 个")
        self.prio_count_label.setObjectName("StatCardValue")
        cl.addWidget(self.prio_count_label)
        cl.addWidget(QLabel("待完成", objectName="StatCardHint"))
        row.addWidget(card)

        # 4) 连续使用（阶段 A：暂无真实数据源，占位）
        card, cl = self._make_stat_card("连续使用", "📅", "#FBA03C")
        self.streak_label = QLabel("—")
        self.streak_label.setObjectName("StatCardValue")
        cl.addWidget(self.streak_label)
        cl.addWidget(QLabel("每日相伴", objectName="StatCardHint"))
        row.addWidget(card)

        layout.addLayout(row)

    def _make_stat_card(self, title: str, icon: str, accent: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("StatCard")
        card.setStyleSheet(
            f"#StatCard {{ background: #1D2233; border-top: 3px solid {accent}; border-radius: 14px; border: 1px solid #20253A; }}"
        )
        card.setMinimumWidth(150)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(4)
        head = QHBoxLayout()
        ic = QLabel(icon)
        ic.setObjectName("StatCardIcon")
        head.addWidget(ic)
        head.addStretch(1)
        cl.addLayout(head)
        t = QLabel(title)
        t.setObjectName("StatCardTitle")
        cl.addWidget(t)
        return card, cl

    # ---- 网格卡片 ----
    def _build_task_card(self, layout: QVBoxLayout) -> None:
        self.today_list = QListWidget()
        self.today_list.setObjectName("TaskList")
        self.today_list.setSpacing(6)
        layout.addWidget(self.today_list)

    def _build_priority_card(self, layout: QVBoxLayout) -> None:
        self.priority_list = QListWidget()
        self.priority_list.setObjectName("TaskList")
        self.priority_list.setSpacing(6)
        layout.addWidget(self.priority_list)
        # V2.1：添加重点入口（高优先级今日任务），空状态友好
        self.add_priority_btn = QPushButton("＋ 添加重点")
        self.add_priority_btn.setObjectName("PopupButton")
        self.add_priority_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_priority_btn.setToolTip("把一项任务设为重点（创建高优先级今日任务）")
        self.add_priority_btn.clicked.connect(self._add_priority)
        layout.addWidget(self.add_priority_btn, 0, Qt.AlignmentFlag.AlignLeft)

    def _build_focus_card(self, layout: QVBoxLayout) -> None:
        """当前专注：大环形 + 状态 + 今日分钟。"""
        self.focus_ring = FocusRing()
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        wrap.addWidget(self.focus_ring)
        wrap.addStretch(1)
        layout.addLayout(wrap)
        self.focus_state_label = QLabel("空闲")
        self.focus_state_label.setObjectName("CardHint")
        self.focus_state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.focus_state_label)
        self.focus_minutes_label = QLabel("今日专注 0 分钟")
        self.focus_minutes_label.setObjectName("CardHint")
        self.focus_minutes_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.focus_minutes_label)
        self.focus_remaining_label = QLabel("剩余 —")
        self.focus_remaining_label.setObjectName("CardHint")
        self.focus_remaining_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.focus_remaining_label)

    def _build_note_card(self, layout: QVBoxLayout) -> None:
        self.note_list = QListWidget()
        self.note_list.setObjectName("NoteList")
        self.note_list.setSpacing(6)
        layout.addWidget(self.note_list)

    def _build_goal_card(self, layout: QVBoxLayout) -> None:
        """当前目标：环形进度 + 目标列表。"""
        self.goal_ring = FocusRing()
        self.goal_ring.setFixedSize(120, 120)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        wrap.addWidget(self.goal_ring)
        wrap.addStretch(1)
        layout.addLayout(wrap)
        self.goal_container = QVBoxLayout()
        self.goal_container.setSpacing(8)
        layout.addLayout(self.goal_container)

    # ---- 数据刷新 ----
    def _today_text(self) -> str:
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
        """V2.1 首屏布局：4 核心统计 + 两排 Grid（首屏可见，减少滚动）。"""
        self._clear(self.cards_layout)
        modules = set(self._modules)

        # 顶部：4 个核心统计（完成/专注/重点/连续——不再让番茄钟独占 KPI）
        if "stats" in modules:
            self._build_stat_cards(self.cards_layout)

        # 第一排：左=今日任务(宽) 右=当前专注
        row1 = QHBoxLayout()
        row1.setSpacing(10)
        left1 = QVBoxLayout()
        left1.setSpacing(10)
        right1 = QVBoxLayout()
        right1.setSpacing(10)

        if "tasks" in modules:
            card, cl = self._make_card("✅ 今日任务")
            left1.addWidget(card)
            self._build_task_card(cl)
        if "focus" in modules:
            card, cl = self._make_card("🎯 当前专注")
            right1.addWidget(card)
            self._build_focus_card(cl)
        if left1.count() or right1.count():
            if left1.count():
                row1.addLayout(left1, 3)
            if right1.count():
                row1.addLayout(right1, 2)
            self.cards_layout.addLayout(row1)

        # 第二排：左=(今日重点 + 当前目标) 右=(今日便签 + 今日计划)
        row2 = QHBoxLayout()
        row2.setSpacing(10)
        left2 = QVBoxLayout()
        left2.setSpacing(10)
        right2 = QVBoxLayout()
        right2.setSpacing(10)

        if "highlights" in modules:
            card, cl = self._make_card("⭐ 今日重点")
            left2.addWidget(card)
            self._build_priority_card(cl)
        if "goals" in modules:
            card, cl = self._make_card("🎯 当前目标")
            left2.addWidget(card)
            self._build_goal_card(cl)
        if "notes" in modules:
            card, cl = self._make_card("📝 今日便签")
            right2.addWidget(card)
            self._build_note_card(cl)
        if "plan" in modules:
            card, cl = self._make_card("🧭 今日计划")
            right2.addWidget(card)
            self._plan_container = cl
        if left2.count() or right2.count():
            if left2.count():
                row2.addLayout(left2, 3)
            if right2.count():
                row2.addLayout(right2, 2)
            self.cards_layout.addLayout(row2)

        # 底部小贴士（可关闭/可隐藏）
        if "tip" in modules:
            tip = QFrame()
            tip.setObjectName("TipBar")
            tip_layout = QHBoxLayout(tip)
            tip_layout.setContentsMargins(16, 10, 16, 10)
            ic = QLabel("🐱")
            tip_layout.addWidget(ic)
            tip_label = QLabel("小贴士：专注是通往高效的桥梁，保持节奏，你会越来越好！ 💜")
            tip_label.setObjectName("TipText")
            tip_layout.addWidget(tip_label)
            tip_layout.addStretch(1)
            close = QPushButton("✕")
            close.setObjectName("TitleBarButton")
            close.setCursor(Qt.CursorShape.PointingHandCursor)
            close.clicked.connect(lambda: tip.hide())
            tip_layout.addWidget(close)
            self.cards_layout.addWidget(tip)

        self.cards_layout.addStretch(1)

        # 数据加载（仅加载已显示模块；统计标签用 getattr 保护）
        if "tasks" in modules or "stats" in modules:
            self._load_tasks()
        if "highlights" in modules:
            self._load_priority()
        if "focus" in modules:
            self._load_focus()
        if "notes" in modules:
            self._load_notes()
        if "goals" in modules:
            self._load_goals()
        if "plan" in modules:
            self._load_plan()
        self._load_truncated_stat_labels()

    def _open_layout_dialog(self) -> None:
        """打开布局自定义对话框：勾选模块 → 保存 config → 重建页面。"""
        dlg = _TodayLayoutDialog(self, self._modules)
        if dlg.exec():
            self._modules = dlg.selected_modules()
            if self.config is not None:
                self.config.today.modules = list(self._modules)
                from core.config import save_config

                save_config(self.config, sections=("today",))
            self.reload()

    def _today_tasks(self) -> list:
        try:
            return list(self.task_manager.list_today())
        except Exception:  # noqa: BLE001
            try:
                return list(self.task_manager.list(date=self.day_manager.today()))
            except Exception:  # noqa: BLE001
                return []

    def _load_tasks(self) -> None:
        self.today_list.clear()
        tasks = self._today_tasks()
        done = sum(1 for t in tasks if is_task_completed(t))
        total = len(tasks)
        rate = int(done / total * 100) if total else 0
        done_lbl = getattr(self, "done_label", None)
        if done_lbl is not None:
            done_lbl.setText(str(done))
        total_lbl = getattr(self, "total_label", None)
        if total_lbl is not None:
            total_lbl.setText(str(total))
        rate_lbl = getattr(self, "rate_label", None)
        if rate_lbl is not None:
            rate_lbl.setText(f"{rate}%")
        bar = getattr(self, "progress_bar", None)
        if bar is not None:
            bar.setValue(rate)
        for task in tasks:
            item = QListWidgetItem()
            row = TodayTaskRow(task)
            row.toggled.connect(self._on_toggle)
            row.edit_requested.connect(self._edit_task)
            item.setSizeHint(row.sizeHint())
            self.today_list.addItem(item)
            self.today_list.setItemWidget(item, row)

    def _load_priority(self) -> None:
        self.priority_list.clear()
        count = 0
        for task in self._today_tasks():
            if getattr(task, "priority", 2) == 1 and is_task_active(task):
                count += 1
                item = QListWidgetItem()
                row = TodayTaskRow(task)
                row.toggled.connect(self._on_toggle)
                row.edit_requested.connect(self._edit_task)
                item.setSizeHint(row.sizeHint())
                self.priority_list.addItem(item)
                self.priority_list.setItemWidget(item, row)
        # V2.1：空状态提示（不出现"标题+大空白"）
        if count == 0:
            empty = QListWidgetItem("今天还没有设置重点，点下方「＋ 添加重点」")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.priority_list.addItem(empty)
        prio_lbl = getattr(self, "prio_count_label", None)
        if prio_lbl is not None:
            prio_lbl.setText(f"{count} 个")

    def _load_focus(self) -> None:
        try:
            stats = self.focus_manager.today_stats() or {}
        except Exception:  # noqa: BLE001
            stats = {}
        minutes = stats.get("minutes", 0)
        count = stats.get("count", 0)
        focus_time_lbl = getattr(self, "focus_time_label", None)
        if focus_time_lbl is not None:
            focus_time_lbl.setText(self._fmt_minutes(minutes))
        pomo_lbl = getattr(self, "pomo_count_label", None)
        if pomo_lbl is not None:
            pomo_lbl.setText(f"{count} 次")
        focus_min_lbl = getattr(self, "focus_minutes_label", None)
        if focus_min_lbl is not None:
            focus_min_lbl.setText(f"今日专注 {minutes} 分钟 · {count} 次")
        hint_lbl = getattr(self, "focus_hint_label", None)
        if hint_lbl is not None:
            hint_lbl.setText(f"今日累计 · {count} 次番茄")
        state = self._focus_state_text()
        focus_state_lbl = getattr(self, "focus_state_label", None)
        if focus_state_lbl is not None:
            focus_state_lbl.setText(state)
        pomo_state_lbl = getattr(self, "pomo_state_label", None)
        if pomo_state_lbl is not None:
            pomo_state_lbl.setText(state)
        remain = self._focus_remaining_text()
        focus_remain_lbl = getattr(self, "focus_remaining_label", None)
        if focus_remain_lbl is not None:
            focus_remain_lbl.setText(f"剩余 {remain}" if remain != "—" else "剩余 —")

    @staticmethod
    def _fmt_minutes(minutes: int) -> str:
        h, m = divmod(int(minutes), 60)
        return f"{h}h {m:02d}m" if h else f"{m}m"

    def _focus_state_text(self) -> str:
        """专注状态：与番茄钟共用 FocusManager.state()（唯一状态源）。"""
        try:
            st = self.focus_manager.state()
        except Exception:  # noqa: BLE001  # 假 service 缺省
            st = "idle"
        return {"running": "专注中 🔥", "paused": "已暂停", "idle": "空闲"}.get(st, "空闲")

    def _focus_remaining_text(self) -> str:
        """剩余时间：优先读 FocusManager（与番茄钟同源，避免两个计时器不一致）。"""
        try:
            if hasattr(self.focus_manager, "remaining_seconds"):
                if self.focus_manager.is_running or self.focus_manager.is_paused:
                    remain = int(self.focus_manager.remaining_seconds())
                    return f"{remain // 60:02d}:{remain % 60:02d}"
                return "—"
        except Exception:  # noqa: BLE001
            pass
        # 回退：旧逻辑（假 service 无 remaining_seconds 时）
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
        self._clear(self.goal_container)
        rows: list[tuple[object, bool]] = []
        seen: set[int] = set()

        def add(goal: object, indent: bool) -> None:
            gid = getattr(goal, "id", id(goal))
            if gid in seen:
                return
            seen.add(gid)
            rows.append((goal, indent))

        try:
            tree = self.goal_manager.tree() or {}
        except Exception:  # noqa: BLE001
            tree = {}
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
            # 无目标时环形置零
            self.goal_ring.set_progress(0.0, "—", "目标")
        else:
            top = rows[0][0]
            prog = int(getattr(top, "progress", 0) or 0)
            self.goal_ring.set_progress(prog / 100.0, f"{prog}%", "月目标")
            for goal, indent in rows:
                self.goal_container.addWidget(self._goal_row(goal, indent=indent))

    def _goal_row(self, goal, indent: bool = False) -> QWidget:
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

    def _load_plan(self) -> None:
        """今日计划：从今日任务中带截止时间的任务生成时间轴（阶段 A）。"""
        self._clear(self._plan_container)
        timed = []
        for task in self._today_tasks():
            due = getattr(task, "due_at", None)
            if due is not None:
                timed.append((due, getattr(task, "title", "")))
        timed.sort(key=lambda x: x[0])
        if not timed:
            hint = QLabel("今天没有定时任务，先专注手头的事吧")
            hint.setObjectName("PageHint")
            self._plan_container.addWidget(hint)
            return
        for due, title in timed:
            row = QHBoxLayout()
            lbl = QLabel(due.strftime("%H:%M") if hasattr(due, "strftime") else str(due))
            lbl.setObjectName("CardHint")
            row.addWidget(lbl)
            dot = QLabel("·")
            dot.setObjectName("CardHint")
            row.addWidget(dot)
            t = QLabel(title)
            t.setObjectName("TaskMeta")
            row.addWidget(t)
            row.addStretch(1)
            self._plan_container.addLayout(row)

    def _load_truncated_stat_labels(self) -> None:
        """统计卡行其余数据已在上方加载；此钩子预留（避免未来缺字段报错）。"""
        pass

    # ---- 交互 ----
    def _on_toggle(self, task_id: int, completed: bool) -> None:
        try:
            if completed:
                self.task_manager.complete(task_id)
            else:
                self.task_manager.reopen(task_id)
        except Exception:  # noqa: BLE001  # 假 service 缺省时静默
            pass
        self.reload()

    # ---- V2.1：今日重点 编辑 / 添加 ----
    def _add_priority(self) -> None:
        """添加重点：新建高优先级今日任务（复用任务对话框，不新建数据结构）。"""
        from gui.task_dialog import TaskDialog

        dialog = TaskDialog(self, goal_manager=self.goal_manager)
        if dialog.exec():
            data = dialog.get_data()
            try:
                self.task_manager.create(
                    priority=1, date=self.day_manager.today(), **data
                )
            except Exception:  # noqa: BLE001
                pass
            # task_changed 信号已自动刷新今日/任务页

    def _edit_task(self, task_id: int) -> None:
        """编辑今日任务 / 重点（复用任务对话框：名称/描述/优先级/截止等）。"""
        from gui.task_dialog import TaskDialog

        try:
            task = self.task_manager.get(task_id)
        except Exception:  # noqa: BLE001
            return
        if task is None:
            return
        dialog = TaskDialog(self, task, goal_manager=self.goal_manager)
        if dialog.exec():
            data = dialog.get_data()
            try:
                self.task_manager.update(task_id, **data)
            except Exception:  # noqa: BLE001
                pass
