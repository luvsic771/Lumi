"""知识库工具单元测试：临时数据库（便签搜索 + 记忆查询）。"""
import pytest

from ai.memory import MemoryStore
from core.database import create_db_engine, create_session_factory, init_db
from core.note_manager import NoteManager
from mcp.knowledge_server import QueryMemoryTool, SearchNotesTool, build_knowledge_tools


@pytest.fixture()
def kb(tmp_path):
    """临时数据库：NoteManager + MemoryStore。"""
    engine = create_db_engine(tmp_path / "kb_test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    yield NoteManager(factory), MemoryStore(factory)
    engine.dispose()


# ---------- 便签搜索 ----------
def test_search_notes_title_match(kb):
    note_manager, _ = kb
    note_manager.create(title="学习Redis", content="redis 数据结构")
    note_manager.create(title="健身计划", content="每周三次")
    result = SearchNotesTool(note_manager).run(keyword="Redis")
    assert result.ok
    assert len(result.data["notes"]) == 1
    assert result.data["notes"][0]["title"] == "学习Redis"


def test_search_notes_content_match(kb):
    note_manager, _ = kb
    note_manager.create(title="读书笔记", content="DeepSeek 接入说明")
    result = SearchNotesTool(note_manager).run(keyword="DeepSeek")
    assert result.ok
    assert len(result.data["notes"]) == 1


def test_search_notes_excludes_deleted(kb):
    note_manager, _ = kb
    note = note_manager.create(title="已删除笔记", content="xxx")
    note_manager.delete(note.id)
    result = SearchNotesTool(note_manager).run(keyword="已删除")
    assert result.ok
    assert len(result.data["notes"]) == 0


def test_search_notes_missing_keyword(kb):
    note_manager, _ = kb
    result = SearchNotesTool(note_manager).run()
    assert not result.ok
    assert "keyword" in result.message


# ---------- 记忆查询 ----------
def test_query_memory_by_type(kb):
    _, memory_store = kb
    memory_store.remember("用户喜欢早睡", type="preference", key="sleep")
    memory_store.remember("会话摘要一", type="session")
    result = QueryMemoryTool(memory_store).run(type="preference")
    assert result.ok
    assert len(result.data["memories"]) == 1
    assert result.data["memories"][0]["content"] == "用户喜欢早睡"
    assert result.data["memories"][0]["type"] == "preference"


def test_query_memory_by_keyword(kb):
    _, memory_store = kb
    memory_store.remember("Java 学习计划", type="fact")
    memory_store.remember("Python 学习计划", type="fact")
    result = QueryMemoryTool(memory_store).run(keyword="Java")
    assert result.ok
    assert len(result.data["memories"]) == 1


def test_query_memory_invalid_type(kb):
    _, memory_store = kb
    result = QueryMemoryTool(memory_store).run(type="bogus")
    assert not result.ok
    assert "非法记忆类型" in result.message


def test_query_memory_empty(kb):
    _, memory_store = kb
    result = QueryMemoryTool(memory_store).run()
    assert result.ok
    assert result.data["memories"] == []


# ---------- 注册表 ----------
def test_build_knowledge_tools_names(kb):
    note_manager, memory_store = kb
    tools = build_knowledge_tools(note_manager, memory_store)
    assert {t.name for t in tools} == {"search_notes", "query_memory"}
