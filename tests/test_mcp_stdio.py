"""MCP stdio 冒烟测试：真实子进程跑 python -m mcp.server 完成完整流程。

环境受限（沙箱禁止子进程管道）时自动跳过，不影响测试基线。
子进程通过 LUMI_DB_PATH / LUMI_FILES_ROOT 隔离到临时目录，
不触碰真实 config.yaml 与 database/。
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PYTHON = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"


def test_stdio_smoke_initialize_tools_flow(tmp_path):
    payload = "\n".join([
        json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}},
        }),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
        json.dumps({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "write_file",
                       "arguments": {"path": "smoke.txt", "content": "冒烟"}},
        }),
        "",
    ])
    env = os.environ.copy()
    env["LUMI_DB_PATH"] = str(tmp_path / "smoke.db")
    env["LUMI_FILES_ROOT"] = str(tmp_path / "files")

    try:
        proc = subprocess.run(
            [str(PYTHON), "-m", "mcp.server"],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=PROJECT_ROOT,
            env=env,
            timeout=30,
        )
    except OSError as exc:  # 沙箱禁止子进程管道
        pytest.skip(f"沙箱限制子进程管道，跳过 stdio 冒烟: {exc}")

    assert proc.returncode == 0, f"服务器异常退出: {proc.stderr}"
    lines = [json.loads(line) for line in proc.stdout.strip().splitlines()]
    assert len(lines) == 3

    # initialize 握手
    assert lines[0]["id"] == 1
    assert lines[0]["result"]["serverInfo"]["name"] == "lumi-mcp"
    assert lines[0]["result"]["protocolVersion"] == "2024-11-05"

    # tools/list
    tools = lines[1]["result"]["tools"]
    assert {t["name"] for t in tools} >= {
        "create_task", "get_schedule", "list_files", "read_file", "write_file",
    }

    # tools/call（写沙箱文件）
    assert lines[2]["result"]["isError"] is False
    assert (tmp_path / "files" / "smoke.txt").exists()
    assert (tmp_path / "files" / "smoke.txt").read_text(encoding="utf-8") == "冒烟"
