"""数据库引擎与会话管理。

设计要点：
- SQLite 开启 WAL 模式与外键约束（每连接生效）；
- 每线程独立 session（sessionmaker 工厂 + session_scope 上下文），
  规避多线程共享 session 导致的并发问题；
- init_db() 建表幂等，可安全重复调用；
- 所有会话操作必须通过 session_scope 提交/回滚，保证事务一致性。
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from core import models  # noqa: F401  # 确保模型类注册到 metadata


def create_db_engine(db_path: Path | str, echo: bool = False) -> Engine:
    """创建 SQLite 引擎，自动创建父目录并启用 WAL/外键。

    :param db_path: 数据库文件路径（推荐绝对路径，来自 Config.database.resolved_path）
    :param echo: 是否打印 SQL 日志（调试用）
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # sqlite:/// 后接 posix 风格路径，兼容 Windows 绝对路径
    url = f"sqlite:///{path.as_posix()}"
    engine = create_engine(  # noqa: F821  # SQLAlchemy.create_engine
        url,
        connect_args={"check_same_thread": False},  # 允许跨线程获取连接（每个线程独立使用）
        echo=echo,
    )
    _register_sqlite_pragmas(engine)
    return engine


def _register_sqlite_pragmas(engine: Engine) -> None:
    """每个新连接建立时执行 PRAGMA 设置。"""

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection, _connection_record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
        finally:
            cursor.close()


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """创建会话工厂（线程安全，每个线程各自创建 Session 实例）。"""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """初始化数据库：创建全部表（幂等）并执行轻量迁移。

    1. create_all 幂等创建全部表（含 V2 新增 goals 表；旧库已有表自动跳过）；
    2. 对旧库 tasks 表缺列执行 ALTER TABLE ADD COLUMN，并回填 date 默认值。
    """
    models.Base.metadata.create_all(engine)
    _run_light_migrations(engine)


def _table_names(engine: Engine) -> set[str]:
    """当前库中已存在的表名集合。"""
    from sqlalchemy import inspect

    return set(inspect(engine).get_table_names())


def _run_light_migrations(engine: Engine) -> None:
    """轻量迁移：检测旧库 tasks 表缺列并补齐，幂等、不损坏旧数据。

    迁移策略（严格按 V2_CONTRACT 第 6 节）：
    - tasks 缺 date/tags/goal_id 则 `ALTER TABLE ADD COLUMN`；
    - 旧任务 date 默认=该行 created_at 的日期字符串（YYYY-MM-DD）；
    - 保证可重复执行（重复调用无副作用）。
    """
    tables = _table_names(engine)
    if "tasks" not in tables:
        return  # 新库由 create_all 建全，无需迁移

    cols = _columns_of(engine, "tasks")
    with engine.begin() as conn:
        if "date" not in cols:
            conn.execute(text('ALTER TABLE tasks ADD COLUMN "date" VARCHAR(10)'))
        if "tags" not in cols:
            # 带默认空串，避免旧行 tags 为 NULL（模型默认亦为 ""）
            conn.execute(
                text('ALTER TABLE tasks ADD COLUMN "tags" VARCHAR(200) NOT NULL DEFAULT \'\'')
            )
        if "goal_id" not in cols:
            # 旧库仅补可空整型列（不强制 DB 级外键，兼容 SQLite ADD COLUMN 限制）
            conn.execute(text('ALTER TABLE tasks ADD COLUMN "goal_id" INTEGER'))

    # 回填 date：旧行默认取 created_at 的日期部分（SQLAlchemy 落库为 ISO 字符串）
    with engine.begin() as conn:
        conn.execute(
            text(
                'UPDATE tasks SET "date" = substr(created_at, 1, 10) '
                'WHERE ("date" IS NULL OR "date" = \'\')'
            )
        )

    # V2.1：goals 表缺 progress_mode 则补齐；旧目标默认手动进度（保留原行为）
    if "goals" in tables:
        goal_cols = _columns_of(engine, "goals")
        if "progress_mode" not in goal_cols:
            with engine.begin() as conn:
                conn.execute(
                    text('ALTER TABLE goals ADD COLUMN "progress_mode" VARCHAR(10) DEFAULT \'manual\'')
                )
                conn.execute(
                    text("UPDATE goals SET progress_mode = 'manual' WHERE progress_mode IS NULL")
                )


def _columns_of(engine: Engine, table: str) -> set[str]:
    """通过 PRAGMA table_info 读取指定表的列名集合。"""
    with engine.begin() as conn:
        rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
        return {row[1] for row in rows}


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """事务作用域：正常退出提交，异常回滚，最后关闭会话。

    用法::

        with session_scope(factory) as session:
            session.add(obj)
    """
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
