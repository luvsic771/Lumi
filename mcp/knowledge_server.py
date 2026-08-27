"""知识库工具：搜便签 / 查 AI 记忆。

实现要点：
- SearchNotesTool 复用 core.note_manager.NoteManager.search（LIKE 匹配标题/内容）；
- QueryMemoryTool 复用 ai.memory.MemoryStore.recall（按类型/关键词过滤，
  返回时刷新 last_access_at）；
- 两者均为只读工具，无副作用。
"""
from __future__ import annotations

from typing import Any

from ai.memory import MemoryStore, TYPE_LABELS
from core.note_manager import NoteManager
from tools.base import BaseTool, ToolResult


class SearchNotesTool(BaseTool):
    """按关键词搜索便签（LIKE 匹配标题或内容）。"""

    name = "search_notes"
    description = "搜索便签：按关键词模糊匹配标题或内容，返回未删除便签"
    parameters = {
        "keyword": {"type": "string", "description": "搜索关键词", "required": True},
        "limit": {"type": "integer", "description": "返回条数上限，默认 10"},
    }

    def __init__(self, note_manager: NoteManager) -> None:
        self.note_manager = note_manager

    def run(self, **kwargs: Any) -> ToolResult:
        keyword = str(kwargs.get("keyword") or "").strip()
        if not keyword:
            return ToolResult.failure("参数缺失：keyword 必填")
        limit = max(int(kwargs.get("limit") or 10), 1)
        notes = self.note_manager.search(keyword, limit=limit)
        items = [
            {
                "id": note.id,
                "title": note.title,
                "preview": (note.content or "")[:100],
                "pinned": note.pinned,
            }
            for note in notes
        ]
        return ToolResult.success(
            f"找到 {len(items)} 条匹配便签", notes=items
        )


class QueryMemoryTool(BaseTool):
    """查询 AI 长期记忆（Memory 表，按类型/关键词过滤）。"""

    name = "query_memory"
    description = "查询 AI 长期记忆：按类型（session/fact/preference）或关键词过滤内容"
    parameters = {
        "type": {"type": "string", "description": "记忆类型：session/fact/preference，默认全部"},
        "keyword": {"type": "string", "description": "内容关键词模糊匹配"},
        "limit": {"type": "integer", "description": "返回条数上限，默认 10"},
    }

    def __init__(self, memory_store: MemoryStore) -> None:
        self.memory_store = memory_store

    def run(self, **kwargs: Any) -> ToolResult:
        mem_type = str(kwargs.get("type") or "").strip() or None
        keyword = str(kwargs.get("keyword") or "").strip() or None
        limit = max(int(kwargs.get("limit") or 10), 1)
        try:
            memories = self.memory_store.recall(type=mem_type, keyword=keyword, limit=limit)
        except ValueError as exc:
            return ToolResult.failure(str(exc))
        items = [
            {
                "id": memory.id,
                "type": memory.type,
                "key": memory.key,
                "content": memory.content,
                "created_at": memory.created_at.isoformat() if memory.created_at else None,
            }
            for memory in memories
        ]
        type_hint = TYPE_LABELS.get(mem_type, mem_type) if mem_type else "全部"
        return ToolResult.success(
            f"查到 {len(items)} 条记忆（类型: {type_hint}）", memories=items
        )


def build_knowledge_tools(
    note_manager: NoteManager,
    memory_store: MemoryStore,
) -> list[BaseTool]:
    """构建全部知识库工具。"""
    return [
        SearchNotesTool(note_manager),
        QueryMemoryTool(memory_store),
    ]
