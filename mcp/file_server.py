"""文件工具壳层：为 MCP 提供文件能力入口。

复用 tools/file_tool.py 的 build_file_tools（列表/读取/写入/整理），
沙箱限定在 files_root 内（默认 ~/LumiFiles），防止越权访问。
"""
from __future__ import annotations

from pathlib import Path

from tools.base import BaseTool
from tools.file_tool import build_file_tools


def build_file_server_tools(files_root: Path | None = None) -> list[BaseTool]:
    """构建文件工具组（沙箱根缺省 ~/LumiFiles，与 GUI 主窗口一致）。"""
    return build_file_tools(files_root or (Path.home() / "LumiFiles"))
