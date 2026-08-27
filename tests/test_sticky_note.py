"""悬浮便签窗口冒烟测试（offscreen 平台）。

沿用主窗口测试的稳定模式：module-scope QApplication + 函数内构造。
"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtWidgets import QApplication

from core.database import create_db_engine, create_session_factory, init_db
from core.note_manager import NoteManager
from gui.sticky_note import StickyNoteWindow


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


def _make_manager(tmp_path) -> NoteManager:
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    return NoteManager(factory)


def test_window_constructs(qt_app, tmp_path):
    """窗口构造并从数据库加载便签内容。"""
    manager = _make_manager(tmp_path)
    note = manager.create(title="测试便签", content="便签内容")
    window = StickyNoteWindow(manager, note.id)
    assert window.title_edit.text() == "测试便签"
    assert window.text_edit.toPlainText() == "便签内容"
    window.close()


def test_edit_saves_to_db(qt_app, tmp_path):
    """编辑后手动保存写回数据库。"""
    manager = _make_manager(tmp_path)
    note = manager.create(title="", content="")
    window = StickyNoteWindow(manager, note.id)
    window.title_edit.setText("新标题")
    window.text_edit.setPlainText("新内容")
    window.save()
    fetched = manager.get(note.id)
    assert fetched.title == "新标题"
    assert fetched.content == "新内容"
    window.close()


def test_color_cycle_changes_note(qt_app, tmp_path):
    """颜色按钮循环切换便签颜色。"""
    manager = _make_manager(tmp_path)
    note = manager.create()
    window = StickyNoteWindow(manager, note.id)
    first = window.note.color
    window._cycle_color()
    assert window.note.color != first
    window.close()


def test_delete_closes_and_emits_signal(qt_app, tmp_path):
    """删除：软删除 + 关闭窗口 + 发出 note_closed 信号。"""
    manager = _make_manager(tmp_path)
    note = manager.create(title="待删")
    window = StickyNoteWindow(manager, note.id)
    closed_ids = []
    window.note_closed.connect(closed_ids.append)
    window._on_delete()
    assert manager.get(note.id) is None
    assert closed_ids == [note.id]
    assert not window.isVisible()


def test_back_button_saves_and_closes(qt_app, tmp_path):
    """「保存并返回」：写库 + 关闭窗口。"""
    manager = _make_manager(tmp_path)
    note = manager.create(title="", content="")
    window = StickyNoteWindow(manager, note.id)
    window.title_edit.setText("返回前标题")
    window.text_edit.setPlainText("返回前内容")
    window._on_back()
    fetched = manager.get(note.id)
    assert fetched.title == "返回前标题"
    assert fetched.content == "返回前内容"
    assert not window.isVisible()


def test_save_shows_saved_feedback(qt_app, tmp_path):
    """保存后底部提示显示"已保存"。"""
    manager = _make_manager(tmp_path)
    note = manager.create(title="", content="")
    window = StickyNoteWindow(manager, note.id)
    window.title_edit.setText("有内容")
    window.save()
    assert "已保存" in window.meta_label.text()
    window.close()


def test_toolbar_buttons_have_icons_and_tooltips(qt_app, tmp_path):
    """工具栏按钮：返回/置顶带图标与明确 tooltip。"""
    manager = _make_manager(tmp_path)
    note = manager.create()
    window = StickyNoteWindow(manager, note.id)
    assert window.back_btn.toolTip() == "保存并返回便签列表"
    assert window.pin_btn.toolTip() == "置顶此便签"
    assert not window.back_btn.icon().isNull()
    assert not window.pin_btn.icon().isNull()
    window.close()
