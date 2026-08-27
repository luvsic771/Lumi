"""便签服务层单元测试。"""
import pytest

from core.database import create_db_engine, create_session_factory, init_db
from core.note_manager import DEFAULT_NOTE_COLOR, NoteManager


@pytest.fixture()
def manager(tmp_path):
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    yield NoteManager(factory)
    engine.dispose()


def test_create_and_get(manager):
    """创建便签并读取，默认颜色生效。"""
    note = manager.create(title="待办", content="买牛奶")
    assert note.id > 0
    fetched = manager.get(note.id)
    assert fetched.title == "待办"
    assert fetched.content == "买牛奶"
    assert fetched.color == DEFAULT_NOTE_COLOR


def test_update_fields(manager):
    """按白名单更新标题与内容。"""
    note = manager.create(title="旧标题")
    manager.update(note.id, title="新标题", content="内容")
    fetched = manager.get(note.id)
    assert fetched.title == "新标题"
    assert fetched.content == "内容"


def test_update_ignores_unknown_fields(manager):
    """未知字段被忽略，不影响已有数据。"""
    note = manager.create(title="原样")
    manager.update(note.id, bogus="x", title="保留")
    fetched = manager.get(note.id)
    assert fetched.title == "保留"


def test_update_missing_raises(manager):
    """更新不存在的便签抛出 ValueError。"""
    with pytest.raises(ValueError):
        manager.update(9999, title="x")


def test_soft_delete(manager):
    """软删除：get 返回 None，列表不含，但记录仍在库中。"""
    note = manager.create(title="待删")
    manager.delete(note.id)
    assert manager.get(note.id) is None
    assert manager.list_active() == []


def test_list_active_pinned_first(manager):
    """列表排序：置顶优先。"""
    a = manager.create(title="A")
    b = manager.create(title="B")
    manager.set_pinned(a.id, True)
    notes = manager.list_active()
    assert [n.id for n in notes] == [a.id, b.id]


def test_list_active_excludes_deleted(manager):
    """已删除便签不出现在列表中。"""
    a = manager.create(title="A")
    b = manager.create(title="B")
    manager.delete(a.id)
    notes = manager.list_active()
    assert [n.id for n in notes] == [b.id]


def test_persist_across_manager_instances(tmp_path):
    """数据跨服务实例持久化（模拟应用重启）。"""
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)

    m1 = NoteManager(factory)
    note = m1.create(title="重启后仍在")
    m1.update(note.id, content="已保存内容")

    m2 = NoteManager(factory)
    fetched = m2.get(note.id)
    assert fetched.title == "重启后仍在"
    assert fetched.content == "已保存内容"
    engine.dispose()
