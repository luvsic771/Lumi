"""便签服务层：封装 Note 表的增删改查。

设计要点：
- 软删除：delete() 只置 deleted_at，不物理删除（为后续回收站预留）；
- 列表查询按 置顶优先 + 更新时间倒序 排序；
- 轻量 CRUD 在调用线程同步执行（SQLite 本地毫秒级，无需异步）。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from core.models import Note

# 便签默认底色（与 gui/theme 深色主题协调）
DEFAULT_NOTE_COLOR = "#3B4B8A"

# 允许通过 update() 修改的字段白名单
_UPDATABLE_FIELDS = frozenset({"title", "content", "color", "pinned"})


class NoteManager:
    """便签数据访问服务。"""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._factory = session_factory

    def create(self, title: str = "", content: str = "", color: str = "") -> Note:
        """创建便签并返回带 id 的对象。"""
        with self._session() as session:
            note = Note(title=title, content=content, color=color or DEFAULT_NOTE_COLOR)
            session.add(note)
            session.flush()
            return note

    def get(self, note_id: int) -> Note | None:
        """按 id 获取便签（含已删除的返回 None）。"""
        with self._session() as session:
            note = session.get(Note, note_id)
            if note is not None and note.deleted_at is not None:
                return None
            return note

    def list_active(self) -> list[Note]:
        """列出全部未删除便签，置顶优先、更新时间倒序。"""
        with self._session() as session:
            notes = (
                session.query(Note)
                .filter(Note.deleted_at.is_(None))
                .order_by(Note.pinned.desc(), Note.updated_at.desc())
                .all()
            )
            return list(notes)

    def search(self, keyword: str, limit: int = 50) -> list[Note]:
        """按关键词模糊搜索便签（LIKE 匹配标题或内容），置顶优先、更新时间倒序。

        供知识库工具（mcp/knowledge_server.py 的 SearchNotesTool）复用。
        """
        with self._session() as session:
            like = f"%{keyword.strip()}%"
            notes = (
                session.query(Note)
                .filter(Note.deleted_at.is_(None))
                .filter(Note.title.like(like) | Note.content.like(like))
                .order_by(Note.pinned.desc(), Note.updated_at.desc())
                .limit(max(1, limit))
                .all()
            )
            return list(notes)

    def update(self, note_id: int, **fields) -> Note:
        """按白名单更新字段并返回更新后的对象。"""
        with self._session() as session:
            note = session.get(Note, note_id)
            if note is None:
                raise ValueError(f"便签不存在: id={note_id}")
            for key, value in fields.items():
                if key in _UPDATABLE_FIELDS:
                    setattr(note, key, value)
            session.flush()
            return note

    def set_pinned(self, note_id: int, pinned: bool) -> Note:
        """切换置顶状态。"""
        return self.update(note_id, pinned=pinned)

    def delete(self, note_id: int) -> None:
        """软删除便签（置 deleted_at）。"""
        with self._session() as session:
            note = session.get(Note, note_id)
            if note is not None:
                note.deleted_at = datetime.now()

    def _session(self):
        """内部会话上下文（提交/回滚/关闭）。"""
        from core.database import session_scope

        return session_scope(self._factory)
