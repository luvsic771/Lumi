"""Lumi 主窗口。

实现要点：
- 无边框 + 透明背景 + 圆角容器 + 阴影（Fluent 风格卡片）；
- 自实现标题栏（拖拽移动 / 最小化 / 置顶 / 关闭）；
- 左侧导航 + QStackedWidget 内容区（AI聊天/便签/任务/番茄钟/设置）；
- 系统托盘常驻：关闭按钮隐藏窗口，托盘菜单控制显示与退出；
- 时间提醒：周期扫描到期任务弹窗，托盘隐藏时依然工作；
- Agent：注册任务/日历/文件工具，供聊天页 Agent 模式调用。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from ai.agent import Agent
from ai.intent_parser import IntentParser
from app.app_context import AppContext
from core.day_manager import DayManager
from core.focus_manager import FocusManager
from core.goal_manager import GoalManager
from core.note_manager import NoteManager
from core.reminder import ReminderService
from core.scheduler import ReminderScheduler
from core.task_manager import TaskManager
from core.version import APP_VERSION
from gui.chat_view import ChatView
from gui.goal_view import GoalView
from gui.icons import create_app_icon
from gui.note_panel import NotePanel
from gui.pet import LumiPet
from gui.pomodoro import PomodoroView
from gui.titlebar_icons import close_icon, minimize_icon, pin_icon
from gui.reminder_popup import ReminderPopup
from gui.settings_view import SettingsView
from gui.task_view import TaskView
from gui.today_view import TodayView
from tools.base import ToolRegistry
from tools.calendar_tool import build_calendar_tools
from tools.day_tool import build_day_tools
from tools.file_tool import build_file_tools
from tools.focus_tool import build_focus_tools
from tools.goal_tool import build_goal_tools
from tools.task_tool import build_task_tools

# 导航页面顺序（索引与 nav_buttons / stack 对齐）
# 0=今日 1=任务 2=规划 3=便签 4=番茄钟 5=AI助手 6=设置
NAV_PAGES = ("🏠 今日", "📋 任务", "🎯 规划", "📝 便签", "⏱ 番茄钟", "🤖 AI助手", "⚙ 设置")


class TitleBar(QWidget):
    """自实现标题栏：应用名 + 置顶/最小化/关闭，支持拖拽移动窗口。"""

    def __init__(self, window: QMainWindow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._window = window
        self._drag_offset: QPoint | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 4, 8, 4)
        layout.setSpacing(4)

        title = QLabel("Lumi 桌面助手")
        title.setObjectName("AppTitle")
        layout.addWidget(title)
        layout.addStretch(1)

        # 窗口置顶（可勾选，图钉图标随状态变色）
        self.pin_btn = QPushButton()
        self.pin_btn.setObjectName("PinButton")
        self.pin_btn.setToolTip("窗口置顶")
        self.pin_btn.setCheckable(True)
        self.pin_btn.setIcon(pin_icon())
        self.pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pin_btn.setFixedSize(34, 28)
        self.pin_btn.toggled.connect(self._on_pin_visual)
        self.pin_btn.toggled.connect(self._toggle_pin)
        layout.addWidget(self.pin_btn)

        # 最小化
        min_btn = QPushButton()
        min_btn.setObjectName("TitleBarButton")
        min_btn.setToolTip("最小化")
        min_btn.setIcon(minimize_icon())
        min_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        min_btn.setFixedSize(34, 28)
        min_btn.clicked.connect(self._window.showMinimized)
        layout.addWidget(min_btn)

        # 关闭（悬停红色底，白色 X 清晰）
        close_btn = QPushButton()
        close_btn.setObjectName("CloseButton")
        close_btn.setToolTip("退出")
        close_btn.setIcon(close_icon())
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedSize(34, 28)
        close_btn.clicked.connect(self._window.close)
        layout.addWidget(close_btn)

    def _on_pin_visual(self, checked: bool) -> None:
        """置顶按钮图标随勾选状态切换颜色。"""
        if checked:
            self.pin_btn.setIcon(pin_icon("#8B9CF8"))
        else:
            self.pin_btn.setIcon(pin_icon())

    def _toggle_pin(self, checked: bool) -> None:
        """切换窗口置顶（修改窗口标志后需重新 show 才生效）。"""
        self._window.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        self._window.show()

    # ---- 拖拽移动窗口 ----
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = (
                event.globalPosition().toPoint()
                - self._window.frameGeometry().topLeft()
            )
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._window.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class MainWindow(QMainWindow):
    """Lumi 主窗口。"""

    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self.context = context
        self.tray: QSystemTrayIcon | None = None
        self._popups: list[ReminderPopup] = []
        self._setup_window()
        self._build_ui()
        self._setup_tray()
        self._setup_reminders()
        self._setup_pet()

    # ---- 窗口基础属性 ----
    def _setup_window(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint
        if self.context.config.app.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(self.context.config.app.name)
        self.resize(1080, 680)
        self.setMinimumSize(920, 600)

    # ---- UI 构建 ----
    def _build_ui(self) -> None:
        # 外层圆角容器（透明窗口内唯一可见元素）
        root = QWidget()
        root.setObjectName("RootContainer")
        shadow = QGraphicsDropShadowEffect(root)
        shadow.setBlurRadius(40)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 160))
        root.setGraphicsEffect(shadow)

        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(1, 1, 1, 1)
        root_layout.setSpacing(0)

        # 左侧导航栏
        sidebar = QWidget()
        sidebar.setObjectName("SideBar")
        sidebar.setFixedWidth(184)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(14, 18, 14, 16)
        side_layout.setSpacing(6)

        # 头部：Logo + 副标题
        logo = QLabel("✦ Lumi")
        logo.setObjectName("SideHeader")
        side_layout.addWidget(logo)
        sub = QLabel("AI 桌面助手")
        sub.setObjectName("SideHeaderSub")
        side_layout.addWidget(sub)
        side_layout.addSpacing(16)

        # 导航按钮（设置置底：先加其余项，末尾单独放置）
        self.nav_buttons: list[QPushButton] = []
        settings_btn: QPushButton | None = None
        for index, name in enumerate(NAV_PAGES):
            btn = QPushButton(name)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav_buttons.append(btn)
            if index == 6:
                settings_btn = btn
                continue
            side_layout.addWidget(btn)

        side_layout.addStretch(1)
        if settings_btn is not None:
            side_layout.addWidget(settings_btn)

        version_label = QLabel(f"v{APP_VERSION} V2")
        version_label.setObjectName("VersionLabel")
        side_layout.addWidget(version_label)

        # 右侧内容区：标题栏 + 页面堆栈
        content = QWidget()
        content.setObjectName("ContentArea")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        self.title_bar = TitleBar(self, content)
        content_layout.addWidget(self.title_bar)

        self.stack = QStackedWidget()
        content_layout.addWidget(self.stack, 1)

        # 先创建全部服务管理器
        self.note_manager = NoteManager(self.context.session_factory)
        self.task_manager = TaskManager(self.context.session_factory)
        self.focus_manager = FocusManager(self.context.session_factory)
        self.goal_manager = GoalManager(self.context.session_factory)
        self.day_manager = DayManager(self.context.session_factory, self.context.config)
        self._setup_agent()

        # 页面组件（AI 助手/便签/任务/番茄钟/设置为真实页面；今日/规划为占位，
        # 由 UI 子代理后续替换为 today_view / goal_view，此处不 import 避免依赖未创建文件）
        self.intent_parser = IntentParser(self.context.llm)
        self.chat_view = ChatView(
            self.context.llm,
            self.intent_parser,
            self.task_manager,
            agent=self.agent,
            memory=self.context.memory,
        )
        self.note_panel = NotePanel(self.note_manager)
        self.task_view = TaskView(self.task_manager, self.goal_manager)
        self.pomodoro_view = PomodoroView(
            self.focus_manager, self.task_manager, config=self.context.config
        )
        self.settings_view = SettingsView(
            self.context, on_pet_toggled=self._set_pet_visible
        )

        # 页面按 NAV_PAGES 顺序入栈
        self.today_view = TodayView(
            self.goal_manager,
            self.day_manager,
            self.task_manager,
            self.focus_manager,
            self.note_manager,
            config=self.context.config,
        )
        self.stack.addWidget(self.today_view)     # 0: 今日
        self.stack.addWidget(self.task_view)      # 1: 任务
        self.goal_view = GoalView(self.goal_manager)
        self.stack.addWidget(self.goal_view)      # 2: 规划
        self.stack.addWidget(self.note_panel)     # 3: 便签
        self.stack.addWidget(self.pomodoro_view)  # 4: 番茄钟
        self.stack.addWidget(self.chat_view)      # 5: AI 助手
        self.stack.addWidget(self.settings_view)  # 6: 设置

        root_layout.addWidget(sidebar)
        root_layout.addWidget(content, 1)
        self.setCentralWidget(root)

        # 数据连通：任务/目标变更统一广播刷新（覆盖 AI 聊天、任务页、今日页、Agent 全部写路径）
        self.task_manager.task_changed.connect(self._refresh_v2_views)
        self.goal_manager.goal_changed.connect(self._refresh_v2_views)

        # 导航切换
        for index, btn in enumerate(self.nav_buttons):
            btn.clicked.connect(lambda _checked=False, i=index: self.switch_page(i))
        self.nav_buttons[0].setChecked(True)

    def _make_placeholder(self, name: str) -> QWidget:
        """生成占位页面（后续里程碑替换为真实页面）。"""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addStretch(1)
        label = QLabel(f"{name}页面\n（对应里程碑实现中）")
        label.setObjectName("PlaceholderLabel")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(label)
        layout.addStretch(1)
        return page

    def _setup_agent(self) -> None:
        """注册 Agent 工具（任务/日历/文件/目标/每日/专注）并创建 Agent。"""
        registry = ToolRegistry()
        registry.register_all(build_task_tools(self.task_manager))
        registry.register_all(build_calendar_tools(self.task_manager))
        # 文件工具限定在用户目录下的 LumiFiles
        files_root = Path.home() / "LumiFiles"
        registry.register_all(build_file_tools(files_root))
        # V2：目标 / 每日 / 专注工具（Agent 可读写 Lumi 核心数据）
        registry.register_all(build_goal_tools(self.goal_manager))
        registry.register_all(build_day_tools(self.day_manager, self.task_manager))
        registry.register_all(build_focus_tools(self.focus_manager))
        self.agent = Agent(self.context.llm, registry)

    # ---- 时间提醒 ----
    def _setup_reminders(self) -> None:
        """创建提醒服务与调度器（托盘隐藏时依然工作；运行中跨天自动归档并刷新页面）。"""
        self.reminder_service = ReminderService(self.context.session_factory)
        self.reminder_service.on_remind = self._show_reminder
        interval_ms = self.context.config.reminder.scan_interval_seconds * 1000
        self.reminder_scheduler = ReminderScheduler(
            self.reminder_service,
            interval_ms,
            parent=self,
            day_manager=self.day_manager,
            on_day_changed=lambda _info: self._refresh_after_day_change(),
        )
        self.reminder_scheduler.start()

    def _refresh_after_day_change(self) -> None:
        """跨天后刷新今日/任务/规划页面（归档昨天的数据、进入新的一天）。"""
        self._refresh_v2_views()

    def _refresh_v2_views(self) -> None:
        """数据变更（AI 建任务/目标变更/跨天等）后刷新今日/任务/规划页，保证数据连通。"""
        self.today_view.reload()
        self.task_view.reload()
        self.goal_view.reload()

    def _show_reminder(self, task) -> None:  # noqa: ANN001
        """到期任务 -> 弹出提醒窗口。"""
        popup = ReminderPopup(task)
        popup.opened.connect(self._on_reminder_open_task)
        if self.context.config.reminder.sound_enabled:
            QApplication.beep()
        self._popups.append(popup)  # 防 GC
        popup.finished.connect(
            lambda: self._popups.remove(popup) if popup in self._popups else None
        )
        popup.show_popup()

    def _on_reminder_open_task(self, task_id: int) -> None:
        """提醒弹窗「打开任务」：切换到任务页并聚焦该任务。"""
        self.show_normal()
        self.switch_page(1)  # 任务页索引
        self.task_view.reload()
        # 高亮对应任务行
        for i in range(self.task_view.list_widget.count()):
            item = self.task_view.list_widget.item(i)
            row = self.task_view.list_widget.itemWidget(item)
            if row is not None and row.task_id == task_id:
                self.task_view.list_widget.setCurrentItem(item)
                self.task_view.list_widget.scrollToItem(item)
                break

    def switch_page(self, index: int) -> None:
        """切换到指定导航页。"""
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)

    # ---- 猫咪桌宠 ----
    def _setup_pet(self) -> None:
        """按配置创建桌宠（设置页开关可随时显隐）。"""
        self.pet: LumiPet | None = None
        if self.context.config.app.show_pet:
            self._create_pet()

    def _create_pet(self) -> None:
        """创建并显示桌宠（幂等：已存在则复用）。"""
        if self.pet is None:
            self.pet = LumiPet(show_main=self.show_normal)
        self.pet.show()

    def _set_pet_visible(self, visible: bool) -> None:
        """设置页「显示桌宠」开关回调：创建/隐藏桌宠。"""
        self.context.config.app.show_pet = visible
        if visible:
            self._create_pet()
        elif self.pet is not None:
            self.pet.hide()

    # ---- 系统托盘 ----
    def _setup_tray(self) -> None:
        if not self.context.config.app.tray_enabled:
            return
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(create_app_icon(), self)
        self.tray.setToolTip(self.context.config.app.name)

        menu = QMenu()
        show_action = menu.addAction("显示主窗口")
        show_action.triggered.connect(self.show_normal)
        menu.addSeparator()
        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(QApplication.instance().quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        """单击托盘图标恢复窗口。"""
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_normal()

    def show_normal(self) -> None:
        """显示并激活主窗口。"""
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:  # noqa: ANN001
        """托盘模式下点击关闭 = 隐藏到托盘，而非退出程序。"""
        if self.tray is not None and self.tray.isVisible():
            self.hide()
            self.tray.showMessage(
                "Lumi",
                "已最小化到托盘，单击图标可恢复窗口",
                QSystemTrayIcon.MessageIcon.Information,
                2000,
            )
            event.ignore()
        else:
            # 真正退出时关闭桌宠（停止其动画定时器）
            if self.pet is not None:
                self.pet.close()
            event.accept()
