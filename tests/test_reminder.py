"""提醒服务单元测试：到期扫描 / 防重复 / 状态过滤。"""
from datetime import datetime, timedelta

import pytest

from core.database import create_db_engine, create_session_factory, init_db
from core.models import TaskStatus
from core.reminder import ReminderService
from core.task_manager import TaskManager


@pytest.fixture()
def env(tmp_path):
    """返回 (ReminderService, TaskManager)。"""
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    yield ReminderService(factory), TaskManager(factory)
    engine.dispose()


def _past(minutes: int = 1) -> datetime:
    return datetime.now() - timedelta(minutes=minutes)


def _future(minutes: int = 60) -> datetime:
    return datetime.now() + timedelta(minutes=minutes)


def test_scan_triggers_due_task(env):
    """到期未提醒任务触发回调并标记。"""
    service, manager = env
    task = manager.create(title="学习 Redis", remind_at=_past())
    triggered = []
    service.on_remind = lambda t: triggered.append(t.id)

    result = service.scan()
    assert [t.id for t in result] == [task.id]
    assert triggered == [task.id]
    assert manager.get(task.id).reminded is True


def test_scan_skips_future_task(env):
    """未到期任务不触发。"""
    service, manager = env
    manager.create(title="未来任务", remind_at=_future())
    triggered = []
    service.on_remind = lambda t: triggered.append(t.id)

    assert service.scan() == []
    assert triggered == []
    assert manager.list()[0].reminded is False


def test_scan_no_duplicate(env):
    """同一任务只提醒一次（reminded 标记）。"""
    service, manager = env
    manager.create(title="一次性提醒", remind_at=_past())
    service.scan()
    assert service.scan() == []  # 第二次扫描不再触发


def test_scan_skips_completed_task(env):
    """已完成任务不提醒。"""
    service, manager = env
    task = manager.create(title="已完成", remind_at=_past())
    manager.complete(task.id)
    assert service.scan() == []


def test_scan_skips_cancelled_task(env):
    """已取消任务不提醒。"""
    service, manager = env
    task = manager.create(title="已取消", remind_at=_past())
    manager.set_status(task.id, TaskStatus.CANCELLED)
    assert service.scan() == []


def test_scan_skips_task_without_remind_time(env):
    """无提醒时间的任务不扫描。"""
    service, manager = env
    manager.create(title="无提醒时间")
    assert service.scan() == []


def test_scan_multiple_tasks(env):
    """多个到期任务全部触发。"""
    service, manager = env
    t1 = manager.create(title="任务1", remind_at=_past(5))
    t2 = manager.create(title="任务2", remind_at=_past(1))
    triggered = []
    service.on_remind = lambda t: triggered.append(t.id)

    result = service.scan()
    assert sorted(t.id for t in result) == sorted([t1.id, t2.id])
    assert sorted(triggered) == sorted([t1.id, t2.id])
    assert manager.get(t1.id).reminded is True
    assert manager.get(t2.id).reminded is True


def test_scan_reentrant_safe(env):
    """回调内再次调用 scan 不产生重复触发（防重入）。"""
    service, manager = env
    manager.create(title="重入任务", remind_at=_past())
    nested_results = []

    def handler(task):
        nested_results.append(service.scan())  # 回调中重入

    service.on_remind = handler
    service.scan()
    assert nested_results == [[]]
