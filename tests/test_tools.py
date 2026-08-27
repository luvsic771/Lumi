"""Agent 工具层单元测试：任务 / 日历 / 文件工具 + 注册表。"""
from datetime import datetime
from pathlib import Path

import pytest

from core.database import create_db_engine, create_session_factory, init_db
from core.task_manager import TaskManager
from tools.base import BaseTool, ToolRegistry, ToolResult
from tools.calendar_tool import GetScheduleTool, SetReminderTool
from tools.file_tool import (
    ListFilesTool,
    ReadFileTool,
    WriteFileTool,
    build_file_tools,
)
from tools.task_tool import (
    CompleteTaskTool,
    CreateTaskTool,
    DeleteTaskTool,
    ListTasksTool,
    build_task_tools,
)


@pytest.fixture()
def task_manager(tmp_path):
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    yield TaskManager(factory)
    engine.dispose()


# ---------- 注册表 ----------
def test_registry_register_and_definitions(task_manager):
    registry = ToolRegistry()
    registry.register_all(build_task_tools(task_manager))
    assert "create_task" in registry
    assert len(registry.list()) == 4
    defs = registry.definitions()
    names = {d["name"] for d in defs}
    assert names == {"create_task", "list_tasks", "complete_task", "delete_task"}
    create_def = next(d for d in defs if d["name"] == "create_task")
    assert create_def["parameters"]["properties"]["title"]["required"] is True


def test_registry_duplicate_raises(task_manager):
    registry = ToolRegistry()
    registry.register(CreateTaskTool(task_manager))
    with pytest.raises(ValueError):
        registry.register(CreateTaskTool(task_manager))


# ---------- 任务工具 ----------
def test_create_task_tool(task_manager):
    tool = CreateTaskTool(task_manager)
    result = tool.run(title="学习Redis", category="学习", priority=1,
                      remind_at="2025-03-20 20:00")
    assert result.ok
    assert result.data["title"] == "学习Redis"
    task = task_manager.get(result.data["task_id"])
    assert task.remind_at is not None


def test_create_task_tool_empty_title(task_manager):
    tool = CreateTaskTool(task_manager)
    result = tool.run(title="  ")
    assert result.ok is False


def test_list_tasks_tool(task_manager):
    task_manager.create(title="任务A", category="学习")
    task_manager.create(title="任务B", category="工作")
    tool = ListTasksTool(task_manager)
    result = tool.run(category="学习")
    assert result.ok
    assert [t["title"] for t in result.data["tasks"]] == ["任务A"]


def test_complete_and_delete_tools(task_manager):
    task = task_manager.create(title="待办")
    assert CompleteTaskTool(task_manager).run(task_id=task.id).ok
    assert task_manager.get(task.id).status.value == "completed"
    assert DeleteTaskTool(task_manager).run(task_id=task.id).ok
    assert task_manager.get(task.id) is None


def test_complete_tool_missing_task(task_manager):
    result = CompleteTaskTool(task_manager).run(task_id=9999)
    assert result.ok is False


# ---------- 日历工具 ----------
def test_set_reminder_tool(task_manager):
    tool = SetReminderTool(task_manager)
    result = tool.run(content="学习SpringBoot", time="2025-03-20 20:00")
    assert result.ok
    task = task_manager.get(result.data["task_id"])
    assert task.title == "学习SpringBoot"
    assert task.remind_at is not None


def test_set_reminder_bad_time(task_manager):
    result = SetReminderTool(task_manager).run(content="x", time="不是时间")
    assert result.ok is False


def test_get_schedule_tool(task_manager):
    task_manager.create(title="今天提醒", remind_at=datetime(2025, 3, 20, 20, 0))
    task_manager.create(title="明天提醒", remind_at=datetime(2025, 3, 21, 9, 0))
    tool = GetScheduleTool(task_manager)
    result = tool.run(date="2025-03-20")
    assert result.ok
    assert [t["title"] for t in result.data["items"]] == ["今天提醒"]
    assert result.data["items"][0]["time"] == "20:00"


# ---------- 文件工具 ----------
@pytest.fixture()
def file_root(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    (root / "note.txt").write_text("你好", encoding="utf-8")
    (root / "report.pdf").write_bytes(b"%PDF")
    (root / "sub").mkdir()
    return root


def test_list_files_tool(file_root):
    tool = ListFilesTool.__new__(ListFilesTool)
    from tools.file_tool import _FileScope

    tool.scope = _FileScope(file_root)
    result = tool.run()
    assert result.ok
    names = {e["name"] for e in result.data["entries"]}
    assert names == {"note.txt", "report.pdf", "sub"}


def test_read_file_tool(file_root):
    from tools.file_tool import _FileScope

    tool = ReadFileTool(_FileScope(file_root))
    result = tool.run(path="note.txt")
    assert result.ok
    assert result.data["content"] == "你好"


def test_write_file_tool(file_root):
    from tools.file_tool import _FileScope

    tool = WriteFileTool(_FileScope(file_root))
    result = tool.run(path="newdir/new.txt", content="内容")
    assert result.ok
    assert (file_root / "newdir" / "new.txt").read_text(encoding="utf-8") == "内容"


def test_file_scope_prevents_escape(file_root, tmp_path):
    from tools.file_tool import _FileScope, WriteFileTool

    scope = _FileScope(file_root)
    tool = WriteFileTool(scope)
    # 尝试越界写入
    result = tool.run(path="../escape.txt", content="x")
    assert result.ok is False
    assert not (tmp_path / "escape.txt").exists()


def test_organize_files_dry_run(file_root):
    from tools.file_tool import _FileScope, OrganizeFilesTool

    tool = OrganizeFilesTool(_FileScope(file_root))
    result = tool.run(dry_run=True)
    assert result.ok
    assert (file_root / "report.pdf").exists()  # dry run 不移动
    pdfs = [p for p in result.data["plan"] if p["file"] == "report.pdf"]
    assert pdfs and pdfs[0]["target"] == "pdf/report.pdf"


def test_organize_files_execute(file_root):
    from tools.file_tool import _FileScope, OrganizeFilesTool

    tool = OrganizeFilesTool(_FileScope(file_root))
    result = tool.run(dry_run=False)
    assert result.ok
    assert result.data["moved"] == 2
    assert (file_root / "pdf" / "report.pdf").exists()
    assert (file_root / "txt" / "note.txt").exists()


def test_build_file_tools(file_root):
    tools = build_file_tools(file_root)
    assert len(tools) == 4
    assert all(isinstance(t, BaseTool) for t in tools)
