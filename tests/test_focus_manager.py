"""番茄钟会话服务单元测试。"""
from datetime import datetime, timedelta

import pytest

from core.database import create_db_engine, create_session_factory, init_db
from core.focus_manager import FocusManager
from core.task_manager import TaskManager


@pytest.fixture()
def env(tmp_path):
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    yield FocusManager(factory), TaskManager(factory)
    engine.dispose()


def test_start_and_finish_writes_record(env):
    """开始+完成写入一条 finished 记录。"""
    focus, _ = env
    session = focus.start(duration_min=25)
    assert focus.is_running is True
    focus.finish()
    assert focus.is_running is False

    record = focus.history(limit=1)[0]
    assert record.id == session.id
    assert record.finished is True
    assert record.duration_min == 25
    assert record.end_at is not None


def test_start_with_task_link(env):
    """开始时可关联任务。"""
    focus, tasks = env
    task = tasks.create(title="写代码")
    session = focus.start(duration_min=45, task_id=task.id)
    focus.finish()
    record = focus.history(limit=1)[0]
    assert record.task_id == task.id
    assert record.duration_min == 45


def test_interrupt_marks_unfinished(env):
    """中断记录结束时间但 finished=False。"""
    focus, _ = env
    focus.start()
    focus.interrupt()
    record = focus.history(limit=1)[0]
    assert record.finished is False
    assert record.end_at is not None
    assert focus.is_running is False


def test_restart_closes_previous(env):
    """未结束就再次 start：旧会话自动中断。"""
    focus, _ = env
    first = focus.start()
    second = focus.start()
    records = focus.history(limit=5)
    assert len(records) == 2
    by_id = {r.id: r for r in records}
    assert by_id[first.id].end_at is not None   # 旧会话被中断
    assert by_id[second.id].end_at is None      # 新会话进行中
    assert focus.is_running is True


def test_finish_without_start_returns_none(env):
    """未开始直接完成/中断返回 None 不崩溃。"""
    focus, _ = env
    assert focus.finish() is None
    assert focus.interrupt() is None


def test_today_stats(env):
    """今日统计：完成次数与专注分钟数。"""
    focus, _ = env
    focus.start(duration_min=25)
    focus.finish()
    focus.start(duration_min=25)
    focus.finish()
    focus.start()          # 未完成不计入
    focus.interrupt()

    stats = focus.today_stats()
    assert stats["count"] == 2
    assert stats["minutes"] >= 50


def test_reset_discards_current(env):
    """reset 丢弃当前状态；start 已写入的记录保留为未完成。"""
    focus, _ = env
    focus.start()
    focus.reset()
    assert focus.is_running is False
    records = focus.history(limit=5)
    assert len(records) == 1          # start 已写库
    assert records[0].finished is False


def test_timer_state_pause_resume(env):
    """V2.1 计时状态：elapsed/remaining 同源；pause 冻结；resume 连续；state 正确。"""
    import time

    focus, _ = env
    assert focus.state() == "idle"

    focus.start(duration_min=25)
    assert focus.state() == "running"
    assert 0 < focus.remaining_seconds() <= 25 * 60

    focus.pause()
    assert focus.state() == "paused"
    frozen = focus.remaining_seconds()
    time.sleep(0.05)
    assert focus.remaining_seconds() == frozen  # 暂停冻结，不再流逝

    focus.resume()
    assert focus.state() == "running"
    time.sleep(0.05)
    assert focus.remaining_seconds() <= frozen  # 续跑后继续流逝

    focus.finish()
    assert focus.state() == "idle"


def test_records_by_date(env):
    """按日查询专注记录。"""
    focus, _ = env
    focus.start(duration_min=25)
    focus.finish()
    today = datetime.now().strftime("%Y-%m-%d")
    today_records = focus.records_by_date(today)
    assert len(today_records) == 1
    assert today_records[0].duration_min == 25
    # 其它日期无记录
    assert focus.records_by_date("2000-01-01") == []
