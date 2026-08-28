"""数据层单元测试：建表 / 四表 CRUD / 事务回滚 / WAL 模式。"""
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from core.database import (
    create_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from core.models import Focus, Memory, Note, Task, TaskStatus


@pytest.fixture()
def db(tmp_path):
    """每个测试独立的临时数据库，返回 (engine, session_factory)。"""
    db_path = tmp_path / "test.db"
    engine = create_db_engine(db_path)
    init_db(engine)
    factory = create_session_factory(engine)
    yield engine, factory
    engine.dispose()


def test_tables_created(db):
    """四张表全部创建成功。"""
    engine, _ = db
    tables = set(inspect(engine).get_table_names())
    assert {"notes", "tasks", "focus_sessions", "memories"} <= tables


def test_wal_mode_enabled(db):
    """WAL 日志模式生效。"""
    engine, _ = db
    with engine.connect() as conn:
        mode = conn.execute(text("PRAGMA journal_mode")).scalar()
    assert mode == "wal"


def test_note_crud(db):
    """便签：创建 / 读取 / 更新 / 软删除。"""
    _, factory = db
    with session_scope(factory) as session:
        note = Note(title="购物清单", content="牛奶、鸡蛋", color="#5A6BB5")
        session.add(note)
    with session_scope(factory) as session:
        fetched = session.query(Note).filter_by(title="购物清单").one()
        assert fetched.content == "牛奶、鸡蛋"
        assert fetched.pinned is False
        assert fetched.deleted_at is None
        # 更新
        fetched.content = "牛奶、鸡蛋、面包"
    with session_scope(factory) as session:
        fetched = session.query(Note).filter_by(title="购物清单").one()
        assert fetched.content == "牛奶、鸡蛋、面包"
        # 软删除
        fetched.deleted_at = datetime.now()
    with session_scope(factory) as session:
        assert session.query(Note).filter_by(title="购物清单").count() == 1
        active = session.query(Note).filter(Note.deleted_at.is_(None)).count()
        assert active == 0


def test_task_defaults_and_status(db):
    """任务默认值与状态枚举。"""
    _, factory = db
    with session_scope(factory) as session:
        session.add(Task(title="学习 Redis"))
    with session_scope(factory) as session:
        task = session.query(Task).one()
        assert task.status == TaskStatus.PENDING
        assert task.priority == 2
        assert task.reminded is False
        assert task.category == "默认"


def test_task_overdue(db):
    """逾期判断：未完成且截止时间已过。"""
    _, factory = db
    past = datetime.now() - timedelta(hours=1)
    with session_scope(factory) as session:
        session.add(Task(title="逾期任务", due_at=past))
        session.add(Task(title="未逾期任务", due_at=datetime.now() + timedelta(days=1)))
        done = Task(title="已完成逾期", due_at=past, status=TaskStatus.COMPLETED)
        session.add(done)
    with session_scope(factory) as session:
        tasks = {t.title: t for t in session.query(Task).all()}
        assert tasks["逾期任务"].is_overdue is True
        assert tasks["未逾期任务"].is_overdue is False
        assert tasks["已完成逾期"].is_overdue is False


def test_focus_with_task_link(db):
    """番茄钟：关联任务 + 完成状态。"""
    _, factory = db
    with session_scope(factory) as session:
        task = Task(title="专注编码")
        session.add(task)
        session.flush()
        session.add(Focus(task_id=task.id, duration_min=25, finished=True))
    with session_scope(factory) as session:
        focus = session.query(Focus).one()
        assert focus.duration_min == 25
        assert focus.finished is True
        assert focus.task.title == "专注编码"


def test_memory_crud(db):
    """记忆表：类型 / 内容 / 时间戳。"""
    _, factory = db
    with session_scope(factory) as session:
        session.add(Memory(type="fact", key="name", content="用户是 Python 开发者"))
    with session_scope(factory) as session:
        mem = session.query(Memory).filter_by(key="name").one()
        assert mem.type == "fact"
        assert mem.created_at is not None
        assert mem.last_access_at is not None


def test_session_scope_rollback_on_error(db):
    """异常时事务回滚，不留脏数据。"""
    _, factory = db
    with pytest.raises(RuntimeError):
        with session_scope(factory) as session:
            session.add(Note(title="将被回滚"))
            raise RuntimeError("模拟错误")
    with session_scope(factory) as session:
        assert session.query(Note).count() == 0


def test_session_scope_commit_on_exit(db):
    """正常退出自动提交。"""
    _, factory = db
    with session_scope(factory) as session:
        session.add(Note(title="正常提交"))
    with session_scope(factory) as session:
        assert session.query(Note).count() == 1


def test_db_path_parent_dir_created(tmp_path):
    """数据库父目录不存在时自动创建。"""
    db_path = tmp_path / "nested" / "dir" / "assistant.db"
    engine = create_db_engine(db_path)
    init_db(engine)
    assert Path(db_path).exists()
    engine.dispose()


# ---- V2 迁移：旧库补列 + date 回填 ----
def _build_legacy_tasks_db(db_path: Path) -> None:
    """构造 V1 风格 tasks 表（无 date/tags/goal_id，且无 goals 表）。"""
    eng = create_engine(f"sqlite:///{db_path.as_posix()}")
    with eng.begin() as conn:
        conn.execute(text(
            "CREATE TABLE tasks ("
            "id INTEGER PRIMARY KEY, title VARCHAR(200), content TEXT, "
            "category VARCHAR(50), priority INTEGER, status VARCHAR(20), "
            "due_at DATETIME, remind_at DATETIME, reminded BOOLEAN, "
            "created_at DATETIME, completed_at DATETIME)"
        ))
        conn.execute(text(
            "INSERT INTO tasks (title, content, category, priority, status, created_at) "
            "VALUES ('旧任务A', '内容A', '默认', 2, 'pending', '2025-01-15 10:00:00.000000')"
        ))
        conn.execute(text(
            "INSERT INTO tasks (title, content, category, priority, status, created_at) "
            "VALUES ('旧任务B', '内容B', '默认', 1, 'completed', '2024-12-31 09:00:00.000000')"
        ))
    eng.dispose()


def test_migration_adds_columns_and_backfills_date(tmp_path):
    """旧库启动时补齐 date/tags/goal_id，date 取 created_at 日期。"""
    db_path = tmp_path / "legacy.db"
    _build_legacy_tasks_db(db_path)
    engine = create_db_engine(db_path)
    init_db(engine)

    cols = {r[1] for r in engine.connect().execute(text("PRAGMA table_info(tasks)")).fetchall()}
    assert {"date", "tags", "goal_id"} <= cols
    # goals 新表已建
    assert "goals" in set(inspect(engine).get_table_names())

    with engine.connect() as conn:
        rows = conn.execute(
            text('SELECT title, "date", tags, goal_id FROM tasks ORDER BY id')
        ).fetchall()
    assert rows[0][0] == "旧任务A"
    assert rows[0][1] == "2025-01-15"   # date 由 created_at 回填
    assert rows[0][2] == ""             # tags 默认空串
    assert rows[0][3] is None           # goal_id 可空
    assert rows[1][1] == "2024-12-31"   # 旧任务 B 亦回填
    engine.dispose()


def test_migration_idempotent(tmp_path):
    """迁移幂等：重复 init_db 无副作用、不报错、不损坏数据。"""
    db_path = tmp_path / "legacy.db"
    _build_legacy_tasks_db(db_path)
    engine = create_db_engine(db_path)
    init_db(engine)
    init_db(engine)  # 第二次执行应安全且列已存在

    cols = {r[1] for r in engine.connect().execute(text("PRAGMA table_info(tasks)")).fetchall()}
    assert {"date", "tags", "goal_id"} <= cols
    with engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM tasks")).scalar()
    assert count == 2  # 原数据无损
    engine.dispose()


def test_new_tasks_columns_on_fresh_db(db):
    """全新库 tasks 即含 V2 三列。"""
    engine, _ = db
    cols = {r[1] for r in engine.connect().execute(text("PRAGMA table_info(tasks)")).fetchall()}
    assert {"date", "tags", "goal_id"} <= cols
    assert "goals" in set(inspect(engine).get_table_names())
