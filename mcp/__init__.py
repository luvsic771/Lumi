"""Lumi MCP Server：零依赖 JSON-RPC 2.0 over stdio 的 MCP 兼容服务器。

设计目标（Phase 4）：
- 纯标准库实现（json + sys.stdio），不依赖 mcp/langgraph 等第三方包；
- 协议子集：initialize / notifications.initialized / ping / tools.list / tools.call
  / logging.setLevel，后续 Phase 扩展 resources / prompts；
- 工具注册复用 tools/base.py 的 ToolRegistry 与现有工具（任务/日历/文件），
  文件工具沙箱限定在指定根目录（默认 ~/LumiFiles）。
"""
from __future__ import annotations

# Phase 4 版本号（对齐 tag v0.4.0 计划）
__version__ = "0.4.0"
