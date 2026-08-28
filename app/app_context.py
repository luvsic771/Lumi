"""全局应用上下文：装配配置 / 数据库引擎 / 会话工厂 / LLM 客户端 / 记忆。

由 app/main.py 创建一次，注入各窗口与服务，避免散落的全局单例。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ai.llm_client import LLMClient
from ai.memory import MemoryStore
from core.config import Config, load_config
from core.database import create_db_engine, create_session_factory, init_db
from core.day_manager import DayManager
from core.goal_manager import GoalManager


@dataclass
class AppContext:
    """应用运行时上下文。"""

    config: Config
    engine: Engine
    session_factory: sessionmaker[Session]
    llm: LLMClient = field(default=None)  # noqa: RUF008
    memory: MemoryStore = field(default=None)  # noqa: RUF008
    goal_manager: GoalManager = field(default=None)  # noqa: RUF008
    day_manager: DayManager = field(default=None)  # noqa: RUF008

    @classmethod
    def create(cls, config: Config | None = None) -> "AppContext":
        """按配置创建上下文并初始化数据库（建表幂等）。"""
        config = config or load_config()
        engine = create_db_engine(config.database.resolved_path)
        init_db(engine)
        factory = create_session_factory(engine)
        return cls(
            config=config,
            engine=engine,
            session_factory=factory,
            llm=LLMClient(config.ai),
            memory=MemoryStore(factory),
            goal_manager=GoalManager(factory),
            day_manager=DayManager(factory, config),
        )
