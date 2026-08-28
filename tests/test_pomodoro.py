"""番茄钟页面冒烟测试（offscreen 平台）。"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtWidgets import QApplication

from core.database import create_db_engine, create_session_factory, init_db
from core.focus_manager import FocusManager
from core.task_manager import TaskManager
from gui.pomodoro import PomodoroView


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


def _make_view(tmp_path) -> tuple[PomodoroView, FocusManager]:
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    focus = FocusManager(factory)
    tasks = TaskManager(factory)
    return PomodoroView(focus, tasks), focus


def test_view_constructs(qt_app, tmp_path):
    """构造成功：初始显示 25:00 与开始按钮。"""
    view, _ = _make_view(tmp_path)
    assert view._state == "idle"
    assert view.start_btn.text() == "▶ 开始专注"
    view.deleteLater()


def test_start_pause_resume(qt_app, tmp_path):
    """开始 -> 暂停 -> 继续 状态流转。"""
    view, _ = _make_view(tmp_path)
    view._on_start_pause()
    assert view._state == "running"
    assert view.start_btn.text() == "⏸ 暂停"

    view._on_start_pause()
    assert view._state == "paused"
    assert view.start_btn.text() == "▶ 继续"

    view._on_start_pause()
    assert view._state == "running"
    view.deleteLater()


def test_tick_uses_focus_manager_remaining(qt_app, tmp_path):
    """V2.1：每秒 tick 从 FocusManager 读取剩余（与当前专注同源，无本地第二计时器）。"""
    view, focus = _make_view(tmp_path)
    view._on_start_pause()
    remain = focus.remaining_seconds()
    assert 0 < remain <= 25 * 60
    view._on_tick()  # tick 仅驱动刷新，不崩
    assert view.ring is not None
    view.deleteLater()


def test_tick_to_zero_finishes_session(qt_app, tmp_path, monkeypatch):
    """倒计时结束（remaining=0）：写库 + 复位 + 统计刷新。"""
    view, focus = _make_view(tmp_path)
    view._on_start_pause()
    monkeypatch.setattr(view.focus_manager, "remaining_seconds", lambda: 0.0)
    view._on_tick()
    assert view._state == "idle"
    record = focus.history(limit=1)[0]
    assert record.finished is True
    view.deleteLater()


def test_manual_finish_writes_record(qt_app, tmp_path):
    """手动完成写库并复位。"""
    view, focus = _make_view(tmp_path)
    view._on_start_pause()
    view._on_finish()
    assert view._state == "idle"
    assert focus.history(limit=1)[0].finished is True
    view.deleteLater()


def test_reset(qt_app, tmp_path):
    """重置回到空闲与初始时长。"""
    view, _ = _make_view(tmp_path)
    view._on_start_pause()
    view._remaining_seconds = 100
    view._on_reset()
    assert view._state == "idle"
    assert view._remaining_seconds == view._total_seconds
    view.deleteLater()


def test_duration_change_in_idle(qt_app, tmp_path):
    """空闲时切换时长更新倒计时。"""
    view, _ = _make_view(tmp_path)
    view.duration_combo.setCurrentIndex(2)  # 90 分钟
    assert view._total_seconds == 90 * 60
    assert view._remaining_seconds == 90 * 60
    view.deleteLater()


def test_task_combo_lists_active_tasks(qt_app, tmp_path):
    """任务下拉显示未完成任务。"""
    engine = create_db_engine(tmp_path / "t.db")
    init_db(engine)
    factory = create_session_factory(engine)
    tasks = TaskManager(factory)
    tasks.create(title="写周报")
    view = PomodoroView(FocusManager(factory), tasks)
    view.reload_tasks()
    titles = [view.task_combo.itemText(i) for i in range(view.task_combo.count())]
    assert "写周报" in titles
    view.deleteLater()


# ============ V2：自定义时长 / 休息设置 / 保存 config ============
from types import SimpleNamespace  # noqa: E402

from gui.pomodoro import CUSTOM_INDEX, POMODORO_DEFAULTS  # noqa: E402


class FakeConfig:
    """带 pomodoro 节的假 config（用于持久化测试）。"""

    def __init__(self) -> None:
        self.pomodoro = SimpleNamespace(**dict(POMODORO_DEFAULTS))


def test_custom_minutes_selectable(qt_app, tmp_path):
    """选择「自定义」后可用 QSpinBox 输入任意分钟。"""
    engine = create_db_engine(tmp_path / "t.db")
    init_db(engine)
    factory = create_session_factory(engine)
    view = PomodoroView(FocusManager(factory), TaskManager(factory))
    view.duration_combo.setCurrentIndex(CUSTOM_INDEX)
    assert view.custom_minutes_spin.isEnabled()
    view.custom_minutes_spin.setValue(50)
    assert view._duration_min == 50
    assert view._total_seconds == 50 * 60
    assert view._remaining_seconds == 50 * 60
    view.deleteLater()


def test_break_settings_loaded_and_saved(qt_app, tmp_path, monkeypatch):
    """休息设置输入保存，且写回 config.pomodoro。"""
    engine = create_db_engine(tmp_path / "t.db")
    init_db(engine)
    session_factory = create_session_factory(engine)
    config = FakeConfig()

    saved = []
    monkeypatch.setattr("gui.pomodoro.save_config", lambda cfg, sections=None: saved.append(cfg))

    view = PomodoroView(FocusManager(session_factory), TaskManager(session_factory), config=config)
    # config 中的默认值应加载到输入框
    assert view.short_break_spin.value() == POMODORO_DEFAULTS["short_break_min"]

    view.short_break_spin.setValue(8)
    view.long_break_spin.setValue(20)
    view.long_break_interval_spin.setValue(6)
    view._save_settings()
    assert view._short_break == 8
    assert view._long_break == 20
    assert view._interval == 6
    # 持久化被调用且写回配置对象
    assert saved
    assert config.pomodoro.short_break_min == 8
    assert config.pomodoro.long_break_min == 20
    assert config.pomodoro.long_break_interval == 6
    view.deleteLater()


def test_custom_focus_persisted(qt_app, tmp_path, monkeypatch):
    """自定义专注时长保存时写入 config.pomodoro.focus_min。"""
    engine = create_db_engine(tmp_path / "t.db")
    init_db(engine)
    session_factory = create_session_factory(engine)
    config = FakeConfig()
    monkeypatch.setattr(
        "gui.pomodoro.save_config", lambda cfg, sections=None: None
    )
    view = PomodoroView(FocusManager(session_factory), TaskManager(session_factory), config=config)
    view.duration_combo.setCurrentIndex(CUSTOM_INDEX)
    view.custom_minutes_spin.setValue(55)
    view._save_settings()
    assert config.pomodoro.focus_min == 55
    view.deleteLater()

