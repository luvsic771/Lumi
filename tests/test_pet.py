"""Lumi 桌宠冒烟测试（offscreen 平台）。

沿用稳定模式：module-scope QApplication + 函数内构造（避免 Qt 原生崩溃 0xC0000409）。
"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import QAbstractAnimation, QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from gui.pet import EXPRESSIONS, LumiPet


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


def test_constructs(qt_app):
    """窗口属性：无边框 + 置顶 + 工具窗 + 120x120。"""
    pet = LumiPet()
    flags = pet.windowFlags()
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert flags & Qt.WindowType.Tool
    assert pet.width() == 120 and pet.height() == 120
    pet.close()


def test_frame_tick_no_crash_and_paints(qt_app):
    """帧循环推进不崩溃，grab 渲染出非空像素（猫咪已绘制）。"""
    pet = LumiPet()
    pet._on_frame()
    pet._on_frame()
    pm = pet.grab()
    assert not pm.isNull()
    img = pm.toImage()
    opaque = sum(
        1
        for x in range(0, 120, 2)
        for y in range(0, 120, 2)
        if img.pixelColor(x, y).alpha() > 0
    )
    assert opaque > 80  # 猫身/脸覆盖面积应远大于此
    pet.close()


def test_grab_every_expression(qt_app):
    """四种表情均能正常渲染（含打盹 zZ 文本与惊讶大眼）。"""
    pet = LumiPet()
    for expr in EXPRESSIONS:
        pet.expression = expr
        pm = pet.grab()
        assert not pm.isNull(), f"expression {expr} 渲染失败"
    pet.close()


def test_blink_animation_runs(qt_app):
    """眨眼动画启动后处于 Running 状态。"""
    pet = LumiPet()
    pet._start_blink(one_shot=True)
    assert pet._blink_anim.state() == QAbstractAnimation.State.Running
    pet._blink_anim.stop()
    pet.close()


def test_expression_cycles(qt_app):
    """表情轮换覆盖全部四种（normal/blink/sleepy/surprised）。"""
    pet = LumiPet()
    seen = {pet.expression}
    for _ in range(4):
        pet._next_expression()
        seen.add(pet.expression)
    assert seen == set(EXPRESSIONS)
    pet.close()


def test_click_switches_expression_no_drag(qt_app):
    """单击（无位移）触发表情切换。"""
    pet = LumiPet()
    pet.move(10, 10)
    before = pet.expression
    g0 = pet.mapToGlobal(QPoint(5, 5))
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(5, 5), QPointF(g0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(pet, press)
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        QPointF(5, 5), QPointF(g0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(pet, release)
    assert pet.expression != before
    pet.close()


def test_drag_moves_window(qt_app):
    """按住拖动使窗口移动；释放后位置保持。"""
    pet = LumiPet()
    pet.move(10, 10)
    g0 = pet.mapToGlobal(QPoint(5, 5))
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(5, 5), QPointF(g0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(pet, press)

    g1 = pet.mapToGlobal(QPoint(30, 25))
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(30, 25), QPointF(g1),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(pet, move)
    assert pet.pos() != QPoint(10, 10)

    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        QPointF(30, 25), QPointF(g1),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(pet, release)
    assert pet.pos() != QPoint(10, 10)
    pet.close()


def test_show_main_callback(qt_app):
    """「显示主窗口」回调可被调用。"""
    calls: list[int] = []
    pet = LumiPet(show_main=lambda: calls.append(1))
    assert pet._show_main is not None
    pet._show_main()
    assert calls == [1]
    pet.close()


def test_settings_toggle_controls_pet(qt_app, tmp_path):
    """设置页「显示桌宠」开关：开=显示，关=隐藏。"""
    from app.app_context import AppContext
    from core.config import Config, DatabaseConfig
    from gui.main_window import MainWindow

    config = Config(database=DatabaseConfig(path=str(tmp_path / "t.db")))
    context = AppContext.create(config)
    window = MainWindow(context)
    try:
        assert window.pet is not None  # show_pet 默认 True -> 已创建
        assert window.pet.isVisible()

        window.settings_view.pet_check.setChecked(False)
        assert window.pet is not None
        assert not window.pet.isVisible()

        window.settings_view.pet_check.setChecked(True)
        assert window.pet.isVisible()
    finally:
        window.close()
