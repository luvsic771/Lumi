"""MCP 协议层单元测试：handle_message() 直接单测（不依赖真实 stdio）。"""
import io
import json

import pytest

from core.database import create_db_engine, create_session_factory, init_db
from core.task_manager import TaskManager
from mcp.server import McpServer
from tools.base import ToolRegistry
from tools.calendar_tool import build_calendar_tools
from tools.file_tool import build_file_tools
from tools.task_tool import build_task_tools

# 默认装配的 10 个工具名（任务 4 + 日历 2 + 文件 4）
EXPECTED_TOOLS = {
    "create_task",
    "list_tasks",
    "complete_task",
    "delete_task",
    "get_schedule",
    "set_reminder",
    "list_files",
    "read_file",
    "write_file",
    "organize_files",
}


@pytest.fixture()
def server(tmp_path):
    """隔离的 MCP 服务器：临时数据库 + 临时文件沙箱。"""
    engine = create_db_engine(tmp_path / "mcp_test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    task_manager = TaskManager(factory)
    registry = ToolRegistry()
    registry.register_all(build_task_tools(task_manager))
    registry.register_all(build_calendar_tools(task_manager))
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir(exist_ok=True)
    registry.register_all(build_file_tools(sandbox))
    yield McpServer(registry)
    engine.dispose()


def send(server: McpServer, request: dict) -> dict:
    """发送请求并解析响应。"""
    response = server.handle_message(json.dumps(request, ensure_ascii=False))
    assert response is not None, f"请求 {request['method']} 应返回响应"
    return json.loads(response)


# ---------- initialize 握手 ----------
def test_initialize_handshake(server):
    result = send(server, {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {}},
    })
    assert result["id"] == 1
    assert result["result"]["protocolVersion"] == "2024-11-05"
    assert result["result"]["capabilities"]["tools"] == {"listChanged": False}
    assert result["result"]["serverInfo"]["name"] == "lumi-mcp"
    assert "version" in result["result"]["serverInfo"]


# ---------- 通知不响应 ----------
def test_notifications_initialized_no_response(server):
    assert server.handle_message(json.dumps({
        "jsonrpc": "2.0",
        "method": "notifications/initialized",
        "params": {},
    })) is None


def test_unknown_notification_no_response(server):
    """未知通知按 JSON-RPC 规范不响应。"""
    assert server.handle_message(json.dumps({
        "jsonrpc": "2.0",
        "method": "notifications/unknown_thing",
        "params": {},
    })) is None


# ---------- ping ----------
def test_ping(server):
    result = send(server, {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {}})
    assert result["result"] == {}


# ---------- tools/list ----------
def test_tools_list_definitions(server):
    result = send(server, {"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}})
    tools = result["result"]["tools"]
    assert len(tools) == 10
    assert {t["name"] for t in tools} == EXPECTED_TOOLS
    for tool in tools:
        assert isinstance(tool["description"], str) and tool["description"]
        schema = tool["inputSchema"]
        assert schema["type"] == "object"
        assert isinstance(schema["properties"], dict)
        assert isinstance(schema.get("required", []), list)


# ---------- tools/call ----------
def test_tools_call_create_task(server):
    result = send(server, {
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {"name": "create_task", "arguments": {"title": "学习Redis"}},
    })
    body = result["result"]
    assert body["isError"] is False
    assert "已创建任务" in body["content"][0]["text"]


def test_tools_call_unknown_tool(server):
    result = send(server, {
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {"name": "no_such_tool", "arguments": {}},
    })
    assert result["result"]["isError"] is True
    assert "未知工具" in result["result"]["content"][0]["text"]


def test_tools_call_missing_name(server):
    result = send(server, {
        "jsonrpc": "2.0",
        "id": 6,
        "method": "tools/call",
        "params": {"arguments": {}},
    })
    assert result["error"]["code"] == -32602


def test_tools_call_bad_arguments_type(server):
    result = send(server, {
        "jsonrpc": "2.0",
        "id": 7,
        "method": "tools/call",
        "params": {"name": "create_task", "arguments": "oops"},
    })
    assert result["error"]["code"] == -32602


def test_tools_call_tool_failure_is_error(server):
    """工具内部失败（如空标题）按 isError 返回，而非 JSON-RPC 错误。"""
    result = send(server, {
        "jsonrpc": "2.0",
        "id": 8,
        "method": "tools/call",
        "params": {"name": "create_task", "arguments": {"title": "  "}},
    })
    assert result["result"]["isError"] is True


# ---------- 文件沙箱 ----------
def test_tools_call_file_sandbox_write_read(server, tmp_path):
    send(server, {
        "jsonrpc": "2.0",
        "id": 9,
        "method": "tools/call",
        "params": {"name": "write_file",
                   "arguments": {"path": "notes/hello.txt", "content": "你好 Lumi"}},
    })
    result = send(server, {
        "jsonrpc": "2.0",
        "id": 10,
        "method": "tools/call",
        "params": {"name": "read_file", "arguments": {"path": "notes/hello.txt"}},
    })
    assert result["result"]["isError"] is False
    assert "你好 Lumi" in result["result"]["content"][0]["text"]


def test_tools_call_file_sandbox_escape_denied(server, tmp_path):
    """越出沙箱根目录的路径必须被拒绝。"""
    result = send(server, {
        "jsonrpc": "2.0",
        "id": 11,
        "method": "tools/call",
        "params": {"name": "read_file", "arguments": {"path": "..\\..\\config.yaml"}},
    })
    assert result["result"]["isError"] is True
    assert "超出允许范围" in result["result"]["content"][0]["text"]


# ---------- JSON-RPC 错误码 ----------
def test_parse_error(server):
    response = server.handle_message("{not json")
    body = json.loads(response)
    assert body["error"]["code"] == -32700


def test_unknown_method(server):
    result = send(server, {"jsonrpc": "2.0", "id": 12, "method": "foo/bar", "params": {}})
    assert result["error"]["code"] == -32601


def test_batch_requests_not_supported(server):
    response = server.handle_message("[1, 2]")
    body = json.loads(response)
    assert body["error"]["code"] == -32600


def test_invalid_request_missing_method(server):
    response = server.handle_message(json.dumps({"jsonrpc": "2.0", "id": 13}))
    body = json.loads(response)
    assert body["error"]["code"] == -32600


def test_invalid_request_wrong_jsonrpc(server):
    response = server.handle_message(json.dumps({"jsonrpc": "1.0", "id": 14, "method": "ping"}))
    body = json.loads(response)
    assert body["error"]["code"] == -32600


# ---------- 进程内 stdio 回环（serve 注入流） ----------
def test_serve_in_process_roundtrip(server):
    """模拟 stdio 会话：initialize -> tools/list -> tools/call -> EOF。"""
    payload = "\n".join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05", "capabilities": {}}}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "list_files", "arguments": {}}}),
    ])
    reader = io.StringIO(payload)
    writer = io.StringIO()
    assert server.serve(reader, writer) == 0

    lines = [json.loads(line) for line in writer.getvalue().strip().splitlines()]
    assert len(lines) == 3
    assert lines[0]["result"]["serverInfo"]["name"] == "lumi-mcp"
    assert {t["name"] for t in lines[1]["result"]["tools"]} == EXPECTED_TOOLS
    assert lines[2]["result"]["isError"] is False
