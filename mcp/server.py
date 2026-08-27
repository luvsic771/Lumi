"""MCP 服务器入口：JSON-RPC 2.0 over stdio 的 MCP 兼容服务器。

用法：
    python -m mcp.server            # 启动 stdio 服务器（每行一个 JSON-RPC 消息）

架构：
    McpServer.handle_message()  协议层纯函数（可单测，不依赖真实 stdio）
    McpServer.serve()           通用读写循环（可注入任意 reader/writer）
    McpServer.serve_stdio()     stdio 绑定（UTF-8 包装 sys.stdin/stdout）
    build_default_registry()    默认装配：任务/日历/文件工具（复用 tools/）

环境变量（测试与部署隔离用，缺省回落 config.yaml / ~/LumiFiles）：
    LUMI_DB_PATH       SQLite 数据库路径
    LUMI_FILES_ROOT    文件工具沙箱根目录
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any, TextIO

from mcp import __version__
from mcp.protocol import (
    INVALID_PARAMS,
    INVALID_REQUEST,
    INTERNAL_ERROR,
    METHOD_NOT_FOUND,
    JsonRpcError,
    make_error,
    make_result,
    parse_message,
)
from tools.base import ToolRegistry


class McpServer:
    """MCP 兼容服务器：初始化握手 + 工具列表 + 工具调用分发。"""

    # 支持的协议版本（MCP 2024-11-05 规范）
    protocol_version = "2024-11-05"

    def __init__(
        self,
        registry: ToolRegistry,
        server_name: str = "lumi-mcp",
        server_version: str = __version__,
    ) -> None:
        self.registry = registry
        self.server_name = server_name
        self.server_version = server_version

    # ---------- 协议分发 ----------

    def handle_message(self, raw: str) -> str | None:
        """处理一行 JSON-RPC 消息，返回响应行；通知/忽略返回 None。"""
        try:
            msg = parse_message(raw)
        except JsonRpcError as exc:
            return make_error(None, exc.code, exc.message)

        method: str = msg["method"]
        params: dict[str, Any] = msg.get("params") or {}
        is_notification = "id" not in msg
        msg_id = msg.get("id")

        handler = getattr(self, f"_handle_{method.replace('/', '_')}", None)
        if handler is None:
            if is_notification:
                return None  # 通知不响应
            return make_error(msg_id, METHOD_NOT_FOUND, f"Method not found: {method}")

        try:
            result = handler(params)
        except JsonRpcError as exc:
            if is_notification:
                return None
            return make_error(msg_id, exc.code, exc.message, exc.data)
        except Exception as exc:  # noqa: BLE001 - 协议层兜底，返回内部错误
            if is_notification:
                return None
            return make_error(msg_id, INTERNAL_ERROR, f"Internal error: {exc}")

        if is_notification:
            return None
        return make_result(msg_id, result)

    # ---------- 方法实现 ----------

    def _handle_initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        """协议握手：协商版本与能力。"""
        return {
            "protocolVersion": self.protocol_version,
            "capabilities": {
                "tools": {"listChanged": False},
            },
            "serverInfo": {
                "name": self.server_name,
                "version": self.server_version,
            },
            "instructions": "Lumi MCP Server：零依赖 JSON-RPC 2.0 over stdio。"
                            "支持 tools/list 与 tools/call。",
        }

    def _handle_notifications_initialized(self, params: dict[str, Any]) -> None:
        """客户端初始化完成通知（无响应）。"""
        return None

    def _handle_notifications_cancelled(self, params: dict[str, Any]) -> None:
        """客户端取消请求通知（忽略）。"""
        return None

    def _handle_ping(self, params: dict[str, Any]) -> dict[str, Any]:
        """心跳：返回空结果。"""
        return {}

    def _handle_logging_setLevel(self, params: dict[str, Any]) -> dict[str, Any]:
        """日志级别设置（接受但不实际影响，保持兼容）。"""
        return {}

    def _handle_tools_list(self, params: dict[str, Any]) -> dict[str, Any]:
        """返回已注册工具定义（MCP inputSchema 格式）。"""
        tools: list[dict[str, Any]] = []
        for tool in self.registry.list():
            definition = tool.to_definition()
            tools.append({
                "name": definition["name"],
                "description": definition["description"],
                "inputSchema": definition["parameters"],
            })
        return {"tools": tools}

    def _handle_tools_call(self, params: dict[str, Any]) -> dict[str, Any]:
        """分发工具调用：成功/失败按 MCP 约定以 isError 结果返回。"""
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or not name:
            raise JsonRpcError(INVALID_PARAMS, "参数缺少工具名 name")
        if not isinstance(arguments, dict):
            raise JsonRpcError(INVALID_PARAMS, "arguments 必须是 JSON 对象")

        tool = self.registry.get(name)
        if tool is None:
            return self._tool_error(f"未知工具: {name}")

        try:
            result = tool.run(**arguments)
        except TypeError as exc:
            return self._tool_error(f"工具参数错误: {exc}")
        except Exception as exc:  # noqa: BLE001 - 工具内部异常兜底
            return self._tool_error(f"工具执行异常: {exc}")

        text = result.summary()
        if result.data:
            text += "\n" + json.dumps(result.data, ensure_ascii=False, default=str)
        return {"content": [{"type": "text", "text": text}], "isError": not result.ok}

    @staticmethod
    def _tool_error(message: str) -> dict[str, Any]:
        """构造工具失败结果（isError=True，非 JSON-RPC 错误）。"""
        return {"content": [{"type": "text", "text": message}], "isError": True}

    # ---------- 读写循环 ----------

    def serve(self, reader: TextIO, writer: TextIO) -> int:
        """通用读写循环：逐行处理直到 EOF。可注入任意流（便于测试）。"""
        for line in reader:
            line = line.strip()
            if not line:
                continue
            response = self.handle_message(line)
            if response is not None:
                writer.write(response + "\n")
                writer.flush()
        return 0

    def serve_stdio(self) -> int:
        """绑定进程 stdio（UTF-8 包装，避免 Windows 控制台 GBK 乱码）。"""
        reader = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
        writer = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
        try:
            return self.serve(reader, writer)
        finally:
            writer.flush()


def build_default_registry(
    db_path: Path | None = None,
    files_root: Path | None = None,
    github_fetch: Any | None = None,
    github_token: str | None = None,
) -> ToolRegistry:
    """装配默认工具注册表（15 工具）：任务 4 + 日历 2 + 文件 4 + GitHub 3 + 知识库 2。

    - db_path 缺省时从 config.yaml 解析（load_config 的 DEFAULT_CONFIG_PATH
      可在测试中 monkeypatch 以隔离写盘路径）；
    - files_root 缺省 ~/LumiFiles（文件沙箱）；
    - github_fetch / github_token 可注入（测试 mock 网络 / 指定 token）。
    """
    from ai.memory import MemoryStore
    from core.config import load_config
    from core.database import create_db_engine, create_session_factory, init_db
    from core.note_manager import NoteManager
    from core.task_manager import TaskManager
    from mcp.file_server import build_file_server_tools
    from mcp.github_server import build_github_tools
    from mcp.knowledge_server import build_knowledge_tools
    from tools.calendar_tool import build_calendar_tools
    from tools.task_tool import build_task_tools

    if db_path is None:
        db_path = load_config().database.resolved_path
    engine = create_db_engine(db_path)
    init_db(engine)
    factory = create_session_factory(engine)

    task_manager = TaskManager(factory)
    registry = ToolRegistry()
    registry.register_all(build_task_tools(task_manager))
    registry.register_all(build_calendar_tools(task_manager))
    # 文件工具（壳层复用 tools/file_tool.py，沙箱默认 ~/LumiFiles）
    registry.register_all(build_file_server_tools(files_root))
    # GitHub 工具（urllib 直连，可注入 fetch 便于测试）
    registry.register_all(build_github_tools(fetch=github_fetch, token=github_token))
    # 知识库工具（便签搜索 + 记忆查询）
    registry.register_all(build_knowledge_tools(
        NoteManager(factory), MemoryStore(factory)
    ))
    return registry


def main() -> int:
    """stdio 服务器入口（python -m mcp.server）。

    支持环境变量 LUMI_DB_PATH / LUMI_FILES_ROOT 覆盖默认路径（测试隔离用）。
    """
    import os

    db_env = os.environ.get("LUMI_DB_PATH")
    files_env = os.environ.get("LUMI_FILES_ROOT")
    registry = build_default_registry(
        db_path=Path(db_env) if db_env else None,
        files_root=Path(files_env) if files_env else None,
    )
    return McpServer(registry).serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
