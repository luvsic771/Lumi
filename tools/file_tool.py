"""文件工具：查看 / 创建 / 整理文件（限制在指定根目录内，防越权）。"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from tools.base import BaseTool, ToolResult


class _FileScope:
    """文件访问范围控制：所有路径解析到根目录内。"""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def resolve(self, rel_path: str) -> Path | None:
        """解析相对路径；越出根目录返回 None。"""
        if not rel_path:
            return None
        target = (self.root / rel_path).resolve()
        if target == self.root or self.root in target.parents:
            return target
        return None


class ListFilesTool(BaseTool):
    """列出目录内容。"""

    name = "list_files"
    description = "列出指定目录下的文件与子目录（相对根目录）"
    parameters = {
        "path": {"type": "string", "description": "相对路径，默认根目录"},
    }

    def __init__(self, scope: _FileScope) -> None:
        self.scope = scope

    def run(self, **kwargs: Any) -> ToolResult:
        target = self.scope.resolve(str(kwargs.get("path") or "."))
        if target is None:
            return ToolResult.failure("路径超出允许范围")
        if not target.exists():
            return ToolResult.failure(f"路径不存在: {kwargs.get('path') or '.'}")
        if not target.is_dir():
            return ToolResult.failure("目标不是目录")
        entries = sorted(
            (
                {
                    "name": p.name,
                    "type": "dir" if p.is_dir() else "file",
                    "size": p.stat().st_size if p.is_file() else None,
                }
                for p in target.iterdir()
            ),
            key=lambda e: e["name"],
        )
        rel = target.relative_to(self.scope.root)
        return ToolResult.success(
            f"目录 {rel or '.'} 共 {len(entries)} 项", entries=entries
        )


class ReadFileTool(BaseTool):
    """读取文件内容（文本）。"""

    name = "read_file"
    description = "读取文本文件内容（相对根目录路径，UTF-8）"
    parameters = {
        "path": {"type": "string", "description": "文件相对路径", "required": True},
        "max_chars": {"type": "integer", "description": "最多读取字符数，默认 2000"},
    }

    def __init__(self, scope: _FileScope) -> None:
        self.scope = scope

    def run(self, **kwargs: Any) -> ToolResult:
        target = self.scope.resolve(str(kwargs.get("path", "")))
        if target is None:
            return ToolResult.failure("路径超出允许范围")
        if not target.is_file():
            return ToolResult.failure(f"文件不存在: {kwargs.get('path')}")
        max_chars = int(kwargs.get("max_chars") or 2000)
        try:
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return ToolResult.failure(f"读取失败: {exc}")
        truncated = len(text) > max_chars
        return ToolResult.success(
            "读取成功" + ("（已截断）" if truncated else ""),
            content=text[:max_chars],
            truncated=truncated,
        )


class WriteFileTool(BaseTool):
    """创建/覆盖文本文件（父目录自动创建）。"""

    name = "write_file"
    description = "创建或覆盖一个文本文件（相对根目录路径）"
    parameters = {
        "path": {"type": "string", "description": "文件相对路径", "required": True},
        "content": {"type": "string", "description": "文件内容", "required": True},
    }

    def __init__(self, scope: _FileScope) -> None:
        self.scope = scope

    def run(self, **kwargs: Any) -> ToolResult:
        target = self.scope.resolve(str(kwargs.get("path", "")))
        if target is None:
            return ToolResult.failure("路径超出允许范围")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(kwargs.get("content", "")), encoding="utf-8")
        except OSError as exc:
            return ToolResult.failure(f"写入失败: {exc}")
        return ToolResult.success(
            f"已写入文件 {target.relative_to(self.scope.root)}",
            size=target.stat().st_size,
        )


class OrganizeFilesTool(BaseTool):
    """整理文件：按扩展名归类到子目录（如 .pdf -> pdf/）。"""

    name = "organize_files"
    description = "把根目录下的散乱文件按扩展名归类到对应子目录"
    parameters = {
        "dry_run": {"type": "boolean", "description": "仅预览不移动，默认 true"},
    }

    def __init__(self, scope: _FileScope) -> None:
        self.scope = scope

    def run(self, **kwargs: Any) -> ToolResult:
        dry_run = bool(kwargs.get("dry_run", True))
        plan: list[dict] = []
        for entry in self.scope.root.iterdir():
            if entry.is_file():
                ext = entry.suffix.lstrip(".").lower() or "无扩展名"
                plan.append({
                    "file": entry.name,
                    "target": f"{ext}/{entry.name}",
                })
        if dry_run:
            return ToolResult.success(
                f"预览：{len(plan)} 个文件待整理", plan=plan
            )
        moved = 0
        for item in plan:
            src = self.scope.root / item["file"]
            dst = self.scope.root / item["target"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            moved += 1
        return ToolResult.success(f"已整理 {moved} 个文件", moved=moved, plan=plan)


def build_file_tools(root: Path) -> list[BaseTool]:
    """构建全部文件工具（限定在 root 内）。"""
    scope = _FileScope(root)
    return [
        ListFilesTool(scope),
        ReadFileTool(scope),
        WriteFileTool(scope),
        OrganizeFilesTool(scope),
    ]
