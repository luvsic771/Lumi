"""任务服务层单元测试。"""
from datetime import datetime, timedelta

import pytest

from core.database import create_db_engine, create_session_factory, init_db
from core.models import TaskStatus
from core.task_manager import TaskManager


@pytest.fixture()
def manager(tmp_path):
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    yield TaskManager(factory)
    engine.dispose()


def test_create_requires_title(manager):
    """标题为空时拒绝创建。"""
    with pytest.raises(ValueError):
        manager.create("   ")


def test_create_and_get(manager):
    """创建任务并读取，默认值正确。"""
    task = manager.create(title="学习 Redis", category="学习", priority=1)
    assert task.id > 0
    fetched = manager.get(task.id)
    assert fetched.title == "学习 Redis"
    assert fetched.status == TaskStatus.PENDING
    assert fetched.priority == 1
    assert fetched.category == "学习"


def test_create_with_dates(manager):
    """创建带截止与提醒时间的任务。"""
    due = datetime.now() + timedelta(days=1)
    remind = datetime.now() + timedelta(hours=2)
    task = manager.create(title="提交报告", due_at=due, remind_at=remind)
    fetched = manager.get(task.id)
    assert fetched.due_at is not None
    assert fetched.remind_at is not None


def test_list_filters(manager):
    """状态 / 分类 / 关键词筛选。"""
    manager.create(title="学习 Redis", category="学习")
    manager.create(title="学习 SpringBoot", category="学习")
    manager.create(title="健身 30 分钟", category="健身")
    done = manager.create(title="已完成事项", category="生活")
    manager.complete(done.id)

    assert len(manager.list(status=TaskStatus.COMPLETED)) == 1
    assert len(manager.list(category="学习")) == 2
    assert len(manager.list(keyword="SpringBoot")) == 1
    assert len(manager.list(category="学习", keyword="Redis")) == 1
    assert len(manager.list()) == 4


def test_complete_and_reopen(manager):
    """完成记录 completed_at；重开清除。"""
    task = manager.create(title="可完成的任务")
    assert task.completed_at is None

    manager.complete(task.id)
    done = manager.get(task.id)
    assert done.status == TaskStatus.COMPLETED
    assert done.completed_at is not None

    manager.reopen(task.id)
    reopened = manager.get(task.id)
    assert reopened.status == TaskStatus.PENDING
    assert reopened.completed_at is None


def test_set_status_in_progress(manager):
    """切换到进行中。"""
    task = manager.create(title="开发中")
    manager.set_status(task.id, TaskStatus.IN_PROGRESS)
    assert manager.get(task.id).status == TaskStatus.IN_PROGRESS


def test_update_fields(manager):
    """更新字段白名单生效。"""
    task = manager.create(title="旧标题")
    manager.update(task.id, title="新标题", priority=1, bogus="x")
    fetched = manager.get(task.id)
    assert fetched.title == "新标题"
    assert fetched.priority == 1


def test_update_missing_raises(manager):
    with pytest.raises(ValueError):
        manager.update(9999, title="x")


def test_delete(manager):
    """删除后无法再获取。"""
    task = manager.create(title="待删除")
    manager.delete(task.id)
    assert manager.get(task.id) is None
    assert manager.list() == []


def test_list_active(manager):
    """list_active 只含未完成任务。"""
    a = manager.create(title="待办A")
    b = manager.create(title="待办B")
    manager.complete(b.id)
    ids = [t.id for t in manager.list_active()]
    assert a.id in ids and b.id not in ids


def test_categories_used_only(manager):
    """categories() 只返回实际使用过的分类。"""
    assert manager.categories() == []
    manager.create(title="学习任务", category="学习")
    manager.create(title="工作汇报", category="工作")
    categories = set(manager.categories())
    assert categories == {"学习", "工作"}


def test_persist_across_manager_instances(tmp_path):
    """任务数据跨服务实例持久化（模拟重启）。"""
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)

    TaskManager(factory).create(title="重启后仍在", category="学习")
    fetched = TaskManager(factory).list()
    assert len(fetched) == 1
    assert fetched[0].title == "重启后仍在"
    engine.dispose()
