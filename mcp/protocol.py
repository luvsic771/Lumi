"""JSON-RPC 2.0 协议层：错误码、消息构造、异常。

与 MCP（Model Context Protocol）规范兼容：
- 传输：JSON-RPC 2.0 over stdio，每行一个 JSON 消息；
- 请求带 id 必须响应；通知（无 id）不响应；
- 错误码遵循 JSON-RPC 2.0 规范（-32700/-32600/-32601/-32602/-32603）。
"""
from __future__ import annotations

import json
from typing import Any

# ---- JSON-RPC 2.0 标准错误码 ----
PARSE_ERROR = -32700      # 无效 JSON
INVALID_REQUEST = -32600  # 请求无效（缺 jsonrpc/method、批处理等）
METHOD_NOT_FOUND = -32601  # 方法不存在
INVALID_PARAMS = -32602   # 参数无效
INTERNAL_ERROR = -32603   # 服务器内部错误

PROTOCOL_VERSION = "2024-11-05"


class JsonRpcError(Exception):
    """携带错误码的 JSON-RPC 异常。"""

    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def make_result(msg_id: Any, result: Any) -> str:
    """构造成功响应 JSON 行（ensure_ascii=False 保留中文）。"""
    return json.dumps(
        {"jsonrpc": "2.0", "id": msg_id, "result": result},
        ensure_ascii=False,
    )


def make_error(msg_id: Any, code: int, message: str, data: Any = None) -> str:
    """构造错误响应 JSON 行。"""
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return json.dumps(
        {"jsonrpc": "2.0", "id": msg_id, "error": error},
        ensure_ascii=False,
    )


def parse_message(raw: str) -> dict[str, Any]:
    """解析一行请求并做基础校验。

    抛 JsonRpcError（由上层转为错误响应）：
    - 无效 JSON -> PARSE_ERROR
    - 非对象 / 缺 jsonrpc / 缺 method / 批处理数组 -> INVALID_REQUEST
    """
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise JsonRpcError(PARSE_ERROR, f"Parse error: {exc}") from exc

    if isinstance(msg, list):
        raise JsonRpcError(INVALID_REQUEST, "Batch requests not supported")
    if (
        not isinstance(msg, dict)
        or msg.get("jsonrpc") != "2.0"
        or not isinstance(msg.get("method"), str)
    ):
        raise JsonRpcError(INVALID_REQUEST, "Invalid Request")
    return msg
