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
    """主窗口构造成功：标题、透明背景、导航按钮数量与页面数一致。"""
    window = _make_window(tmp_path)
    assert window.windowTitle() == "Lumi"
    assert window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert len(window.nav_buttons) == len(NAV_PAGES) == 5
    assert window.stack.count() == 5
    window.close()


def test_nav_switch_page(qt_app, tmp_path):
    """点击导航按钮切换到对应页面。"""
    window = _make_window(tmp_path)
    window.nav_buttons[2].click()
    assert window.stack.currentIndex() == 2
    assert window.nav_buttons[2].isChecked()

    window.nav_buttons[0].click()
    assert window.stack.currentIndex() == 0
    assert window.nav_buttons[0].isChecked()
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
