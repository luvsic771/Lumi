"""长期记忆单元测试：remember / recall / forget / clear 与有界记忆块。"""
from datetime import datetime

import pytest

from ai.memory import (
    MEMORY_TYPE_FACT,
    MEMORY_TYPE_PREFERENCE,
    MemoryStore,
)
from core.database import create_db_engine, create_session_factory, init_db, session_scope
from core.models import Memory


@pytest.fixture()
def store(tmp_path):
    """临时数据库上的 MemoryStore。"""
    engine = create_db_engine(tmp_path / "memory.db")
    init_db(engine)
    return MemoryStore(create_session_factory(engine))


# ---- 写入 ----
def test_remember_and_recall(store):
    memory = store.remember("用户是 Python 开发者")
    assert memory.type == MEMORY_TYPE_FACT
    assert memory.key == ""
    rows = store.recall()
    assert len(rows) == 1
    assert rows[0].content == "用户是 Python 开发者"


def test_remember_with_key_upserts(store):
    """带 key 时同键记忆覆盖而非追加。"""
    store.remember("第一版", key="user_info")
    store.remember("第二版", key="user_info")
    rows = store.recall()
    assert len(rows) == 1
    assert rows[0].content == "第二版"


def test_remember_validation(store):
    with pytest.raises(ValueError):
        store.remember("   ")
    with pytest.raises(ValueError):
        store.remember("内容", type="unknown")


# ---- 读取 ----
def test_recall_filter_by_type(store):
    store.remember("用户是开发者", type=MEMORY_TYPE_FACT)
    store.remember("喜欢深色主题", type=MEMORY_TYPE_PREFERENCE)
    assert len(store.recall(type=MEMORY_TYPE_FACT)) == 1
    assert len(store.recall(type=MEMORY_TYPE_PREFERENCE)) == 1
    assert len(store.recall(type="session")) == 0


def test_recall_filter_by_keyword(store):
    store.remember("学习Java中", type=MEMORY_TYPE_FACT)
    store.remember("喜欢深色主题", type=MEMORY_TYPE_PREFERENCE)
    rows = store.recall(keyword="Java")
    assert len(rows) == 1
    assert rows[0].content == "学习Java中"


def test_recall_touches_last_access_at(store):
    """recall 触碰 last_access_at（LRU 友好）。"""
    with session_scope(store._factory) as session:
        session.add(
            Memory(
                type=MEMORY_TYPE_FACT,
                content="旧记忆",
                created_at=datetime(2020, 1, 1),
                last_access_at=datetime(2020, 1, 1),
            )
        )
    memory = store.recall(limit=1)[0]
    assert memory.last_access_at > datetime(2020, 1, 1)


def test_get_and_get_by_key(store):
    memory = store.remember("按key检索", key="k1")
    assert store.get(memory.id).content == "按key检索"
    assert store.get_by_key(MEMORY_TYPE_FACT, "k1").content == "按key检索"
    assert store.get_by_key(MEMORY_TYPE_FACT, "不存在") is None


def test_list_orders_newest_first(store):
    first = store.remember("最早")
    second = store.remember("最新")
    rows = store.list()
    assert rows[0].content == "最新"
    assert rows[-1].content == "最早"


def test_recall_invalid_type_raises(store):
    with pytest.raises(ValueError):
        store.recall(type="unknown")


# ---- 删除 ----
def test_forget(store):
    memory = store.remember("待删除")
    assert store.forget(memory.id) is True
    assert store.forget(memory.id) is False
    assert store.recall() == []


def test_forget_by_key(store):
    store.remember("待删除", key="del")
    assert store.forget_by_key(MEMORY_TYPE_FACT, "del") is True
    assert store.forget_by_key(MEMORY_TYPE_FACT, "del") is False


def test_clear_by_type(store):
    store.remember("事实1", type=MEMORY_TYPE_FACT)
    store.remember("事实2", type=MEMORY_TYPE_FACT)
    store.remember("偏好1", type=MEMORY_TYPE_PREFERENCE)
    assert store.clear(type=MEMORY_TYPE_FACT) == 2
    assert len(store.recall()) == 1


def test_clear_all(store):
    store.remember("事实1")
    store.remember("偏好1", type=MEMORY_TYPE_PREFERENCE)
    assert store.clear() == 2
    assert store.recall() == []


def test_clear_invalid_type_raises(store):
    with pytest.raises(ValueError):
        store.clear(type="unknown")


# ---- 提示词注入 ----
def test_build_memory_block_empty(store):
    assert store.build_memory_block() == ""


def test_build_memory_block_format(store):
    store.remember("用户是 Python 开发者", type=MEMORY_TYPE_FACT)
    store.remember("喜欢深色主题", type=MEMORY_TYPE_PREFERENCE)
    block = store.build_memory_block()
    assert block.startswith("【长期记忆】")
    assert "- [事实] 用户是 Python 开发者" in block
    assert "- [偏好] 喜欢深色主题" in block


def test_build_memory_block_bounded(store):
    """记忆块受条数与字符数双重约束，控制 Token 消耗。"""
    for i in range(10):
        store.remember("x" * 100, type=MEMORY_TYPE_FACT)
    block = store.build_memory_block(limit=5, max_chars=120)
    assert len(block) <= 120
    assert block.count("\n") <= 5  # 表头 + 最多 5 条
