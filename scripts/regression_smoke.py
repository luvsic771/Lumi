"""Lumi Debug Session —— 源码版集成回归冒烟脚本（打包版对照基线）。

用法:  .\\.venv\\Scripts\\python.exe scripts/regression_smoke.py [--keep]

覆盖：首启文件生成 / 便签持久化 / 任务CRUD筛选 / 提醒防重复 /
番茄钟统计 / AI无Key降级 / Agent降级 / 主窗口与桌宠装配。

全部数据写入临时目录（build/regress/），不触碰真实 config.yaml 与 database/。
退出码：0 = 全部通过；1 = 存在失败项。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
WORK = Path(tempfile.mkdtemp(prefix="lumi_regress_", dir=REPO_ROOT / "build"))
sys.path.insert(0, str(REPO_ROOT))

_results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    _results.append((name, bool(ok), detail))
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {name}" + (f"  -- {detail}" if detail else ""))


def new_config() -> "Config":
    """构造指向临时目录的 Config（数据库在临时工作区）。"""
    from core.config import Config

    cfg = Config()
    cfg.database.path = str(WORK / "database" / "assistant.db")
    cfg.app.show_pet = True
    cfg.reminder.scan_interval_seconds = 1
    return cfg


def fresh_context():
    """创建全新 AppContext（模拟一次应用启动）。"""
    from app.app_context import AppContext

    return AppContext.create(new_config())


def wait_for(predicate, timeout_s: float = 10.0) -> bool:
    """轮询事件循环直到条件满足或超时。"""
    loop = QEventLoop()
    deadline = time.time() + timeout_s

    def tick() -> None:
        if predicate():
            loop.quit()
        elif time.time() > deadline:
            loop.quit()
        else:
            QTimer.singleShot(50, tick)

    QTimer.singleShot(0, tick)
    loop.exec()
    return predicate()


def test_first_run_files() -> None:
    """首次启动：config.yaml 自动从 example 生成；数据库自动建库建表。"""
    import core.config as cfgmod

    # 1) config.yaml 自动生成（模拟全新用户环境）
    ex_cfg = WORK / "cfg" / "config.yaml"
    ex_dir = ex_cfg.parent
    ex_dir.mkdir(parents=True, exist_ok=True)
    old_default, old_example = cfgmod.DEFAULT_CONFIG_PATH, cfgmod.EXAMPLE_CONFIG_PATH
    # 把 example 指向真实模板，默认路径指向临时位置（不存在 -> 触发复制）
    cfgmod.DEFAULT_CONFIG_PATH = ex_cfg
    cfgmod.EXAMPLE_CONFIG_PATH = REPO_ROOT / "config" / "config.example.yaml"
    try:
        loaded = cfgmod.load_config()
        ok = ex_cfg.exists() and loaded.app.name == "Lumi"
        check("首启 config.yaml 自动生成", ok, str(ex_cfg))
    finally:
        cfgmod.DEFAULT_CONFIG_PATH, cfgmod.EXAMPLE_CONFIG_PATH = old_default, old_example

    # 2) 数据库自动创建（AppContext.create 幂等建表）
    ctx = fresh_context()
    db_file = ctx.config.database.resolved_path
    ok = db_file.exists()
    from sqlalchemy import inspect

    tables = set(inspect(ctx.engine).get_table_names())
    ok = ok and {"notes", "tasks", "focus_sessions", "memories"} <= tables
    check("首启数据库自动创建+建表", ok, f"{db_file} tables={sorted(tables)}")
    ctx.engine.dispose()


def test_notes_persistence() -> None:
    """便签：新建/编辑 + 重启（新上下文同库）后保留。"""
    ctx1 = fresh_context()
    nm = __import__("core.note_manager", fromlist=["NoteManager"]).NoteManager
    mgr = nm(ctx1.session_factory)
    note = mgr.create(title="回归便签", content="内容A")
    mgr.update(note.id, content="内容B", pinned=True)
    note_id = note.id
    ctx1.engine.dispose()

    ctx2 = fresh_context()  # 模拟重启
    mgr2 = nm(ctx2.session_factory)
    got = mgr2.get(note_id)
    ok = got is not None and got.content == "内容B" and got.pinned
    active = mgr2.list_active()
    check("便签新建/编辑/重启保留", ok, f"id={note_id} active={len(active)}")
    ctx2.engine.dispose()


def test_tasks_crud_filter() -> None:
    """任务：CRUD + 状态/分类/关键词筛选。"""
    from core.task_manager import TaskManager
    from core.models import TaskStatus

    ctx = fresh_context()
    mgr = TaskManager(ctx.session_factory)
    t1 = mgr.create("学习SpringBoot", category="学习", priority=1,
                    remind_at=datetime.now() - timedelta(minutes=1))
    t2 = mgr.create("写周报", category="工作", priority=2)
    mgr.complete(t2.id)

    ok1 = len(mgr.list(status=TaskStatus.PENDING)) == 1
    ok2 = len(mgr.list(category="学习")) == 1
    ok3 = len(mgr.list(keyword="Spring")) == 1
    ok4 = mgr.get(t1.id).status == TaskStatus.PENDING
    mgr.complete(t1.id)
    ok5 = mgr.get(t1.id).status == TaskStatus.COMPLETED and mgr.get(t1.id).completed_at is not None
    mgr.reopen(t1.id)
    ok6 = mgr.get(t1.id).status == TaskStatus.PENDING
    mgr.update(t1.id, title="学习SpringBoot v2")
    ok7 = mgr.get(t1.id).title == "学习SpringBoot v2"
    mgr.delete(t1.id)
    ok8 = mgr.get(t1.id) is None
    check("任务 CRUD + 筛选", all([ok1, ok2, ok3, ok4, ok5, ok6, ok7, ok8]),
          f"pending={ok1} cat={ok2} kw={ok3} flow={ok4 and ok5 and ok6} upd={ok7} del={ok8}")
    ctx.engine.dispose()


def test_reminder_no_duplicate() -> None:
    """提醒：到期触发回调；再次扫描不重复提醒；完成任务不提醒。"""
    from core.reminder import ReminderService
    from core.task_manager import TaskManager
    from datetime import datetime, timedelta

    ctx = fresh_context()
    mgr = TaskManager(ctx.session_factory)
    due = mgr.create("到期任务", remind_at=datetime.now() - timedelta(minutes=5))
    future = mgr.create("未来任务", remind_at=datetime.now() + timedelta(hours=1))
    done = mgr.create("已完成任务", remind_at=datetime.now() - timedelta(minutes=5))
    mgr.complete(done.id)

    svc = ReminderService(ctx.session_factory)
    fired: list = []
    svc.on_remind = lambda task: fired.append(task.id)

    first = svc.scan()
    second = svc.scan()  # 防重复：第二次扫描不应再触发
    ok1 = due.id in fired and done.id not in fired and future.id not in fired
    ok2 = len(first) == 1 and len(second) == 0
    ok3 = mgr.get(due.id).reminded is True
    check("提醒到期触发/防重复/完成不提醒", ok1 and ok2 and ok3,
          f"fired={sorted(fired)} first={len(first)} second={len(second)}")
    ctx.engine.dispose()


def test_pomodoro_stats() -> None:
    """番茄钟：开始/完成/中断 + 今日统计。"""
    from core.focus_manager import FocusManager

    ctx = fresh_context()
    fm = FocusManager(ctx.session_factory)
    s1 = fm.start(duration_min=25)
    ok1 = fm.is_running
    fm.finish()
    ok2 = not fm.is_running and fm.history()[0].finished
    s3 = fm.start(duration_min=15)
    fm.interrupt()
    ok3 = not fm.is_running and len(fm.history()) == 2
    stats = fm.today_stats()
    ok4 = stats["count"] == 1 and stats["minutes"] == 25
    check("番茄钟开始/完成/中断/统计", ok1 and ok2 and ok3 and ok4, f"stats={stats}")
    ctx.engine.dispose()


def test_chat_no_key_degradation() -> None:
    """AI 聊天：无 API Key 发送 -> 友好降级提示气泡（不崩溃）。"""
    from gui.chat_view import ChatView
    from ai.intent_parser import IntentParser
    from core.task_manager import TaskManager
    from ai.llm_client import LLMClient
    from core.config import AIConfig

    ctx = fresh_context()
    llm = LLMClient(AIConfig())  # api_key 为空
    parser = IntentParser(llm)
    mgr = TaskManager(ctx.session_factory)
    view = ChatView(llm, parser, mgr)
    view.resize(800, 600)
    view.show()
    view.input_edit.setPlainText("你好，帮我介绍一下Lumi")
    view._send()

    def got_reply() -> bool:
        for i in range(view.message_list.count()):
            w = view.message_list.itemWidget(view.message_list.item(i))
            if w is not None and "API Key" in w.text():
                return True
        return False

    ok = wait_for(got_reply, timeout_s=8.0)
    check("聊天无Key降级提示", ok, "气泡应含 'API Key' 文案")
    view.close()


def test_agent_no_key_degradation() -> None:
    """Agent：无 API Key -> 降级回答（本地意图仍可用）。"""
    from ai.agent import Agent
    from ai.llm_client import LLMClient
    from core.config import AIConfig
    from tools.base import ToolRegistry
    from tools.task_tool import build_task_tools
    from core.task_manager import TaskManager

    ctx = fresh_context()
    mgr = TaskManager(ctx.session_factory)
    reg = ToolRegistry()
    reg.register_all(build_task_tools(mgr))
    agent = Agent(LLMClient(AIConfig()), reg)
    result = agent.run("创建任务：明天买牛奶")
    ok = (result.ok is False) and ("API Key" in result.answer)
    check("Agent无Key降级", ok, result.answer[:60])
    ctx.engine.dispose()


def test_main_window_assembly() -> None:
    """主窗口：无边框/透明/尺寸/5页导航/切换/关闭行为/桌宠装配。"""
    from gui.main_window import MainWindow

    ctx = fresh_context()
    win = MainWindow(ctx)
    from PySide6.QtCore import Qt

    flags = win.windowFlags()
    ok1 = bool(flags & Qt.WindowType.FramelessWindowHint)
    ok2 = win.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    ok3 = win.stack.count() == 5
    win.switch_page(2)
    ok4 = win.stack.currentIndex() == 2 and win.nav_buttons[2].isChecked()
    win.switch_page(0)
    ok5 = win.stack.currentIndex() == 0

    # 桌宠：show_pet=True -> 已创建且可见；隐藏回调 -> pet.hide()
    ok6 = win.pet is not None and win.pet.isVisible()
    win._set_pet_visible(False)
    ok7 = win.pet is not None and not win.pet.isVisible()
    win._set_pet_visible(True)
    ok8 = win.pet is not None and win.pet.isVisible()
    check("主窗口装配/导航/桌宠开关", all([ok1, ok2, ok3, ok4, ok5, ok6, ok7, ok8]),
          f"frameless={ok1} translucent={ok2} pages={ok3} nav={ok4 and ok5} pet={ok6}/{ok7}/{ok8}")

    # 关闭：offscreen 无托盘 -> closeEvent accept（真正退出）
    win.close()
    ok9 = not win.isVisible()
    check("关闭行为（无托盘=退出）", ok9)

    # 桌宠关闭后动画定时器停止（防泄漏）
    pet = win.pet
    timers_off = pet is None or (not pet._frame_timer.isActive() and not pet._blink_timer.isActive())
    check("桌宠关闭停止动画定时器", timers_off)
    win.close()


def main() -> int:
    from PySide6.QtCore import qVersion

    app = QApplication.instance() or QApplication(sys.argv)
    print(f"Lumi 源码版回归冒烟  工作区: {WORK}")
    print(f"Python: {sys.version.split()[0]}  Qt: {qVersion()}")
    print("=" * 60)

    test_first_run_files()
    test_notes_persistence()
    test_tasks_crud_filter()
    test_reminder_no_duplicate()
    test_pomodoro_stats()
    test_chat_no_key_degradation()
    test_agent_no_key_degradation()
    test_main_window_assembly()

    print("=" * 60)
    fails = [r for r in _results if not r[1]]
    print(f"结果: {len(_results) - len(fails)}/{len(_results)} 通过")
    for name, ok, detail in _results:
        if not ok:
            print(f"  FAIL: {name} -- {detail}")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
