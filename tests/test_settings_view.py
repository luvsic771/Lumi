"""设置页冒烟测试（offscreen 平台）。"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtWidgets import QApplication

from app.app_context import AppContext
from core.config import Config, DatabaseConfig, load_config
from gui.settings_view import SettingsView


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


def _make_view(tmp_path) -> tuple[SettingsView, Config]:
    config = Config(database=DatabaseConfig(path=str(tmp_path / "test.db")))
    context = AppContext.create(config)
    return SettingsView(context), config


def test_view_constructs(qt_app, tmp_path):
    """设置页构造成功，开关反映配置。"""
    view, config = _make_view(tmp_path)
    assert view.pin_check.isChecked() == config.app.always_on_top
    assert view.sound_check.isChecked() == config.reminder.sound_enabled
    view.deleteLater()


def test_toggle_pin_persists(qt_app, tmp_path, monkeypatch):
    """切换置顶开关写回配置文件（隔离到临时路径）。"""
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("app:\n  name: Lumi\n", encoding="utf-8")
    monkeypatch.setattr("core.config.DEFAULT_CONFIG_PATH", cfg_file)

    view, config = _make_view(tmp_path)
    view.pin_check.setChecked(True)
    assert config.app.always_on_top is True

    loaded = load_config()  # 无参读取被 patch 的路径
    assert loaded.app.always_on_top is True
    view.deleteLater()


def test_toggle_sound_updates_config(qt_app, tmp_path, monkeypatch):
    """切换声音开关更新内存配置（隔离写盘路径）。"""
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("app:\n  name: Lumi\n", encoding="utf-8")
    monkeypatch.setattr("core.config.DEFAULT_CONFIG_PATH", cfg_file)

    view, config = _make_view(tmp_path)
    view.sound_check.setChecked(False)
    assert config.reminder.sound_enabled is False

    loaded = load_config()
    assert loaded.reminder.sound_enabled is False
    view.deleteLater()
