"""主窗口冒烟测试（offscreen 平台运行，无需真实显示器）。

注意：经定位，PySide6 + pytest 在"function-scope fixture 分离"模式下
会触发 Qt 原生崩溃（0xC0000409），因此本文件采用
"module-scope QApplication + 测试函数内构造窗口"的稳定模式。
"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.app_context import AppContext
from core.config import Config, DatabaseConfig
from gui.main_window import NAV_PAGES, MainWindow


@pytest.fixture(scope="module")
def qt_app():
    """复用单个 QApplication 实例。"""
    application = QApplication.instance() or QApplication([])
    yield application


def _make_window(tmp_path) -> MainWindow:
    """构造使用临时数据库的主窗口。"""
    config = Config(database=DatabaseConfig(path=str(tmp_path / "test.db")))
    context = AppContext.create(config)
    return MainWindow(context)


def test_window_constructs(qt_app, tmp_path):
    """主窗口构造成功：标题、透明背景、导航按钮数量与页面数一致（7 页）。"""
    window = _make_window(tmp_path)
    assert window.windowTitle() == "Lumi"
    assert window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert len(window.nav_buttons) == len(NAV_PAGES) == 7
    assert window.stack.count() == 7
    window.close()


def test_nav_pages_order(qt_app, tmp_path):
    """导航顺序与索引符合契约。"""
    from gui.main_window import NAV_PAGES

    assert NAV_PAGES == (
        "🏠 今日", "📋 任务", "🎯 规划", "📝 便签", "⏱ 番茄钟", "🤖 AI助手", "⚙ 设置",
    )


def test_service_exposed(qt_app, tmp_path):
    """主窗口暴露 V2 服务：goal_manager / day_manager / 各视图。"""
    window = _make_window(tmp_path)
    assert hasattr(window, "goal_manager")
    assert hasattr(window, "day_manager")
    assert hasattr(window, "task_view")
    assert hasattr(window, "task_manager")
    assert hasattr(window, "note_panel")
    assert hasattr(window, "pomodoro_view")
    assert hasattr(window, "settings_view")
    assert hasattr(window, "chat_view")
    window.close()


def test_nav_switch_page(qt_app, tmp_path):
    """点击导航按钮切换到对应页面。"""
    window = _make_window(tmp_path)
    window.nav_buttons[1].click()
    assert window.stack.currentIndex() == 1
    assert window.nav_buttons[1].isChecked()

    window.nav_buttons[0].click()
    assert window.stack.currentIndex() == 0
    assert window.nav_buttons[0].isChecked()
    window.close()


def test_placeholder_pages(qt_app, tmp_path):
    """今日/规划为占位页，其余为真实页面。"""
    window = _make_window(tmp_path)
    # 0=今日（占位）、2=规划（占位）：非任务/聊天等真实页
    assert window.stack.widget(0) is not None
    assert window.stack.widget(0) is not window.task_view
    assert window.stack.widget(2) is not window.task_view
    assert window.stack.widget(2) is not window.chat_view
    # 真实页面位置
    assert window.stack.widget(1) is window.task_view
    assert window.stack.widget(3) is window.note_panel
    assert window.stack.widget(4) is window.pomodoro_view
    assert window.stack.widget(5) is window.chat_view
    assert window.stack.widget(6) is window.settings_view
    window.close()


def test_reminder_open_switches_to_task_page(qt_app, tmp_path):
    """提醒弹窗打开任务 -> 切换到任务页(索引 1)，而非旧索引 2。"""
    window = _make_window(tmp_path)
    # 用不存在的任务 id 触发回调：应切到任务页并安全 reload
    window._on_reminder_open_task(9999)
    assert window.stack.currentIndex() == 1
    window.close()


def test_pin_toggle_changes_flags(qt_app, tmp_path):
    """置顶按钮切换 WindowStaysOnTopHint 标志。"""
    window = _make_window(tmp_path)
    window.title_bar.pin_btn.setChecked(True)
    assert window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    window.title_bar.pin_btn.setChecked(False)
    assert not (window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
    window.close()


def test_tray_handling_safe(qt_app, tmp_path):
    """offscreen 平台下托盘不可用时不崩溃（构造路径安全）。"""
    window = _make_window(tmp_path)
    assert hasattr(window, "tray")
    window.close()


def test_title_bar_buttons_icons_and_tooltips(qt_app, tmp_path):
    """标题栏按钮：图钉/最小化/关闭均带图标与功能提示。"""
    from PySide6.QtWidgets import QPushButton

    window = _make_window(tmp_path)
    tb = window.title_bar
    assert tb.pin_btn.toolTip() == "窗口置顶"
    assert not tb.pin_btn.icon().isNull()
    tooltips = {b.toolTip() for b in tb.findChildren(QPushButton)}
    assert "最小化" in tooltips
    assert "退出" in tooltips
    window.close()
