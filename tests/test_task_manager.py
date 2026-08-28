"""任务服务层单元测试。"""
from datetime import datetime, timedelta

import pytest

from core.database import create_db_engine, create_session_factory, init_db
from core.goal_manager import GoalManager
from core.models import TaskStatus
from core.task_manager import TaskManager


@pytest.fixture()
def manager(tmp_path):
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    yield TaskManager(factory)
    engine.dispose()


@pytest.fixture()
def managers(tmp_path):
    """同一临时库上的 任务 + 目标 双服务（验证 goal_id 关联）。"""
    engine = create_db_engine(tmp_path / "test.db")
    init_db(engine)
    factory = create_session_factory(engine)
    yield TaskManager(factory), GoalManager(factory)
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


# ---- V2 扩展：date / tags / goal_id ----
def test_create_with_date_tags_goal(managers):
    """创建时指定归属日 / 标签 / 目标，且默认值正确。"""
    task_mgr, goal_mgr = managers
    goal = goal_mgr.create(name="学习目标")
    task = task_mgr.create(title="带属性", date="2026-01-01", tags="学习,重要", goal_id=goal.id)
    fetched = task_mgr.get(task.id)
    assert fetched.date == "2026-01-01"
    assert fetched.tags == "学习,重要"
    assert fetched.goal_id == goal.id


def test_create_defaults_to_today(manager):
    """未指定 date 时默认今天；tags 默认空串。"""
    from datetime import datetime

    task = manager.create(title="默认日期")
    fetched = manager.get(task.id)
    assert fetched.date == datetime.now().strftime("%Y-%m-%d")
    assert fetched.tags == ""


def test_list_filters_v2(managers):
    """date / tags / goal_id 组合过滤。"""
    task_mgr, goal_mgr = managers
    goal_a = goal_mgr.create(name="目标A")
    goal_b = goal_mgr.create(name="目标B")
    task_mgr.create(title="A", date="2026-01-01", tags="学习")
    task_mgr.create(title="B", date="2026-01-02", tags="工作,重要", goal_id=goal_a.id)
    task_mgr.create(title="C", date="2026-01-01", tags="生活", goal_id=goal_a.id)
    task_mgr.create(title="D", date="2026-01-01", tags="学习", goal_id=goal_b.id)

    assert len(task_mgr.list(date="2026-01-01")) == 3
    assert len(task_mgr.list(tags="工作")) == 1
    assert len(task_mgr.list(goal_id=goal_a.id)) == 2
    assert len(task_mgr.list(date="2026-01-01", goal_id=goal_a.id)) == 1


def test_list_by_date_and_today(manager):
    """按日查询与今日任务。"""
    manager.create(title="今日任务", date="2099-12-12")
    manager.create(title="昨日任务", date="1999-01-01")
    assert len(manager.list_by_date("2099-12-12")) == 1
    assert len(manager.list_by_date("1999-01-01")) == 1
    # list_today 只包含真实今天归属的任务（无则空）
    assert manager.list_today() == []


def test_list_history_dates(manager):
    """历史日期倒序，仅过去日期且去重。"""
    from datetime import datetime, timedelta

    today = datetime.now().strftime("%Y-%m-%d")
    d1 = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    d2 = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")
    manager.create(title="前日", date=d2)
    manager.create(title="昨日A", date=d1)
    manager.create(title="昨日B", date=d1)
    manager.create(title="今日", date=today)

    assert manager.list_history_dates() == [d1, d2]


def test_carry_forward_task(manager):
    """顺延：复制为新今日任务，原任务保留。"""
    original = manager.create(title="顺延任务", date="2025-01-01", tags="重要")
    new_task = manager.carry_forward(original.id)

    assert new_task.id != original.id
    assert new_task.title == "顺延任务"
    assert new_task.status == TaskStatus.PENDING
    assert manager.get(original.id) is not None
    assert manager.get(original.id).date == "2025-01-01"


def test_update_fields_v2(managers):
    """update 白名单支持 date / tags / goal_id。"""
    task_mgr, goal_mgr = managers
    goal = goal_mgr.create(name="关联目标")
    task = task_mgr.create(title="改属性", date="2025-01-01")
    task_mgr.update(task.id, date="2026-06-06", tags="新标签", goal_id=goal.id, bogus="x")
    fetched = task_mgr.get(task.id)
    assert fetched.date == "2026-06-06"
    assert fetched.tags == "新标签"
    assert fetched.goal_id == goal.id


def test_task_changed_signal_on_mutations(manager):
    """任务写操作触发 task_changed 信号（供今日/任务页联动刷新）。"""
    fired = []
    manager.task_changed.connect(lambda: fired.append(True))
    task = manager.create(title="信号A")
    assert len(fired) == 1
    manager.update(task.id, title="信号B")
    manager.complete(task.id)
    manager.reopen(task.id)
    assert len(fired) == 4
    manager.delete(task.id)
    assert len(fired) == 5
