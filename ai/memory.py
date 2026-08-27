"""AI 记忆存储：会话 / 事实 / 偏好 的持久化读写。

对应 ORM：core.models.Memory（memories 表，embedding 预留向量字段）。

职责：
- remember：写入记忆；提供 key 时按 (type, key) 幂等更新（事实/偏好覆盖式更新），
  避免同一事实反复累积；
- recall：按类型 / 关键词检索（关键词走 content LIKE，零向量依赖，离线可用），
  并刷新 last_access_at（LRU 友好）；
- forget / clear：删除单条或按类型清理；
- build_memory_block：把记忆格式化为有界文本块，
  供 ChatContext.build(memory_block=...) 注入系统提示（控制 Token 消耗）。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from core.models import Memory

MEMORY_TYPE_SESSION = "session"        # 会话摘要（随会话推进覆盖更新）
MEMORY_TYPE_FACT = "fact"              # 用户事实（长期）
MEMORY_TYPE_PREFERENCE = "preference"  # 用户偏好（长期）
VALID_TYPES = (MEMORY_TYPE_SESSION, MEMORY_TYPE_FACT, MEMORY_TYPE_PREFERENCE)

# 记忆类型 -> 中文标签（用于提示词注入）
TYPE_LABELS = {
    MEMORY_TYPE_SESSION: "会话",
    MEMORY_TYPE_FACT: "事实",
    MEMORY_TYPE_PREFERENCE: "偏好",
}

DEFAULT_BLOCK_LIMIT = 5      # 注入系统提示的记忆条数上限
DEFAULT_BLOCK_CHARS = 400    # 注入文本总字符上限（Token 预算保护）


class MemoryStore:
    """记忆数据访问服务（会话级与跨会话长期记忆）。"""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._factory = session_factory

    # ---- 写入 ----
    def remember(
        self,
        content: str,
        type: str = MEMORY_TYPE_FACT,
        key: str | None = None,
    ) -> Memory:
        """写入记忆；带 key 时按 (type, key) 幂等更新。

        :param content: 记忆内容（必填）
        :param type: session / fact / preference
        :param key: 记忆键（检索用）；提供时同键记忆被覆盖而非追加
        """
        text = (content or "").strip()
        if not text:
            raise ValueError("记忆内容不能为空")
        if type not in VALID_TYPES:
            raise ValueError(f"非法记忆类型: {type!r}（可选: {'/'.join(VALID_TYPES)}）")
        memory_key = (key or "").strip()

        with self._session() as session:
            if memory_key:
                existing = (
                    session.query(Memory)
                    .filter(Memory.type == type, Memory.key == memory_key)
                    .first()
                )
                if existing is not None:
                    existing.content = text
                    existing.last_access_at = datetime.now()
                    session.flush()
                    return existing
            memory = Memory(type=type, key=memory_key, content=text)
            session.add(memory)
            session.flush()
            return memory

    # ---- 读取 ----
    def get(self, memory_id: int) -> Memory | None:
        """按 id 获取单条记忆。"""
        with self._session() as session:
            return session.get(Memory, memory_id)

    def get_by_key(self, type: str, key: str) -> Memory | None:
        """按 (type, key) 获取单条记忆。"""
        with self._session() as session:
            return (
                session.query(Memory)
                .filter(Memory.type == type, Memory.key == (key or "").strip())
                .first()
            )

    def recall(
        self,
        type: str | None = None,
        keyword: str | None = None,
        limit: int = 50,
    ) -> list[Memory]:
        """检索记忆并刷新 last_access_at（按创建时间倒序）。

        :param type: 按类型过滤；None 表示全部
        :param keyword: 内容关键词模糊匹配；None 表示不限
        :param limit: 返回条数上限
        """
        if type is not None and type not in VALID_TYPES:
            raise ValueError(f"非法记忆类型: {type!r}")
        with self._session() as session:
            query = session.query(Memory)
            if type is not None:
                query = query.filter(Memory.type == type)
            if keyword:
                like = f"%{keyword.strip()}%"
                query = query.filter(Memory.content.like(like))
            memories = (
                query.order_by(Memory.created_at.desc()).limit(max(1, limit)).all()
            )
            now = datetime.now()
            for memory in memories:
                memory.last_access_at = now  # 触碰时间，供 LRU/热度排序
            return list(memories)

    def list(self, type: str | None = None, limit: int = 50) -> list[Memory]:
        """按创建时间倒序列出记忆（不触碰 last_access_at）。"""
        if type is not None and type not in VALID_TYPES:
            raise ValueError(f"非法记忆类型: {type!r}")
        with self._session() as session:
            query = session.query(Memory)
            if type is not None:
                query = query.filter(Memory.type == type)
            return list(
                query.order_by(Memory.created_at.desc()).limit(max(1, limit)).all()
            )

    # ---- 删除 ----
    def forget(self, memory_id: int) -> bool:
        """删除单条记忆，返回是否存在。"""
        with self._session() as session:
            memory = session.get(Memory, memory_id)
            if memory is None:
                return False
            session.delete(memory)
            return True

    def forget_by_key(self, type: str, key: str) -> bool:
        """按 (type, key) 删除记忆。"""
        with self._session() as session:
            memory = (
                session.query(Memory)
                .filter(Memory.type == type, Memory.key == (key or "").strip())
                .first()
            )
            if memory is None:
                return False
            session.delete(memory)
            return True

    def clear(self, type: str | None = None) -> int:
        """清空全部（或指定类型）记忆，返回删除条数。"""
        with self._session() as session:
            query = session.query(Memory)
            if type is not None:
                if type not in VALID_TYPES:
                    raise ValueError(f"非法记忆类型: {type!r}")
                query = query.filter(Memory.type == type)
            count = query.count()
            if count:
                query.delete(synchronize_session=False)
            return count

    # ---- 提示词注入 ----
    def build_memory_block(
        self,
        type: str | None = None,
        limit: int = DEFAULT_BLOCK_LIMIT,
        max_chars: int = DEFAULT_BLOCK_CHARS,
    ) -> str:
        """把最近记忆格式化为有界文本块；无记忆时返回空串。

        注入示例（接入 ChatContext.build）：::

            ctx.build(memory_block=store.build_memory_block())
        """
        memories = self.recall(type=type, limit=limit)
        if not memories:
            return ""
        lines = ["【长期记忆】"]
        used = len(lines[0])
        for memory in memories:
            label = TYPE_LABELS.get(memory.type, memory.type)
            line = f"- [{label}] {memory.content}"
            if used + len(line) + 1 > max_chars:
                break
            lines.append(line)
            used += len(line) + 1
        return "\n".join(lines)

    def _session(self):
        """内部会话上下文（提交/回滚/关闭）。"""
        from core.database import session_scope

        return session_scope(self._factory)
