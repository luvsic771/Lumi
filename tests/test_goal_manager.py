"""目标服务层单元测试。"""
from datetime import datetime

import pytest

from core.database import create_db_engine, create_session_factory, init_db
from core.goal_manager import GoalManager
from core.models import GOAL_STATUS_NOT_STARTED


@pytest.fixture()
def manager(tmp_path):
    engine = create_db_engine(tmp_path / "goal.db")
    init_db(engine)
    factory = create_session_factory(engine)
    yield GoalManager(factory)
    engine.dispose()


def test_create_requires_name(manager):
    """目标名称为空时拒绝创建。"""
    with pytest.raises(ValueError):
        manager.create("   ")


def test_create_and_get_defaults(manager):
    """创建目标并读取，默认值正确。"""
    goal = manager.create(name="年度计划", type="year", deadline=datetime(2026, 1, 1))
    assert goal.id > 0
    fetched = manager.get(goal.id)
    assert fetched.name == "年度计划"
    assert fetched.type == "year"
    assert fetched.progress == 0
    assert fetched.status == GOAL_STATUS_NOT_STARTED
    assert fetched.created_at is not None
    assert fetched.updated_at is not None


def test_list_filters(manager):
    """状态 / 类型 / 父目标过滤。"""
    manager.create(name="年目标", type="year")
    manager.create(name="月目标A", type="month")
    month_b = manager.create(name="月目标B", type="month")
    manager.create(name="周目标", type="week", parent_goal_id=month_b.id)

    assert len(manager.list(type="month")) == 2
    assert len(manager.list(status=GOAL_STATUS_NOT_STARTED)) == 4
    assert len(manager.list(parent_goal_id=month_b.id)) == 1
    assert len(manager.list()) == 4


def test_update_whitelist(manager):
    """更新白名单生效，非白名单字段被忽略。"""
    goal = manager.create(name="旧目标")
    manager.update(goal.id, name="新目标", progress=50, bogus="x")
    fetched = manager.get(goal.id)
    assert fetched.name == "新目标"
    assert fetched.progress == 50


def test_update_missing_raises(manager):
    with pytest.raises(ValueError):
        manager.update(9999, name="x")


def test_set_progress_clamps(manager):
    """进度钳制到 0-100。"""
    goal = manager.create(name="进度目标")
    manager.set_progress(goal.id, 150)
    assert manager.get(goal.id).progress == 100
    manager.set_progress(goal.id, -10)
    assert manager.get(goal.id).progress == 0


def test_set_progress_completes(manager):
    """进度 100 自动置状态「已完成」。"""
    goal = manager.create(name="完成目标")
    manager.set_progress(goal.id, 60)
    assert manager.get(goal.id).status == GOAL_STATUS_NOT_STARTED
    manager.set_progress(goal.id, 100)
    assert manager.get(goal.id).status == "已完成"


def test_set_status_validates(manager):
    """非法状态被拒绝，合法状态生效。"""
    goal = manager.create(name="状态目标")
    with pytest.raises(ValueError):
        manager.set_status(goal.id, "不存在状态")
    manager.set_status(goal.id, "进行中")
    assert manager.get(goal.id).status == "进行中"
    manager.set_status(goal.id, "已暂停")
    assert manager.get(goal.id).status == "已暂停"


def test_delete(manager):
    """删除后无法再获取。"""
    goal = manager.create(name="待删除")
    manager.delete(goal.id)
    assert manager.get(goal.id) is None
    assert manager.list() == []


def test_children_and_tree(manager):
    """层级：年→月→周。"""
    year = manager.create(name="2025 年", type="year")
    month = manager.create(name="5月", type="month", parent_goal_id=year.id)
    week = manager.create(name="第1周", type="week", parent_goal_id=month.id)

    # children 直接关联
    kids = manager.children(year.id)
    assert [g.id for g in kids] == [month.id]

    # tree 邻接：{目标: 其子目标}；按 id 归一化便于跨会话对象比较
    tree = manager.tree()
    tree_by_id = {g.id: [c.id for c in children] for g, children in tree.items()}
    assert month.id in tree_by_id[year.id]
    assert week.id in tree_by_id[month.id]
    assert tree_by_id[week.id] == []  # 叶子无子目标


def test_persist_across_manager_instances(tmp_path):
    """目标数据跨服务实例持久化。"""
    engine = create_db_engine(tmp_path / "goal.db")
    init_db(engine)
    factory = create_session_factory(engine)

    GoalManager(factory).create(name="重启后仍在", type="year")
    fetched = GoalManager(factory).list()
    assert len(fetched) == 1
    assert fetched[0].name == "重启后仍在"
    engine.dispose()


def test_goal_changed_signal_on_mutations(tmp_path):
    """目标写操作触发 goal_changed 信号（供规划/今日页联动刷新）。"""
    engine = create_db_engine(tmp_path / "g.db")
    init_db(engine)
    factory = create_session_factory(engine)
    manager = GoalManager(factory)

    fired = []
    manager.goal_changed.connect(lambda: fired.append(True))
    goal = manager.create(name="目标A")
    assert len(fired) == 1
    manager.set_progress(goal.id, 50)
    manager.set_status(goal.id, "进行中")
    assert len(fired) == 3
    manager.delete(goal.id)
    assert len(fired) == 4
    engine.dispose()


def test_auto_progress_from_tasks(tmp_path):
    """auto 模式：进度 = 关联任务完成率（V2.1 进度数据来源真实）。"""
    from core.task_manager import TaskManager

    engine = create_db_engine(tmp_path / "g.db")
    init_db(engine)
    factory = create_session_factory(engine)
    gm = GoalManager(factory)
    tm = TaskManager(factory)

    goal = gm.create(name="自动目标", progress_mode="auto")
    t1 = tm.create(title="任务1", goal_id=goal.id)
    t2 = tm.create(title="任务2", goal_id=goal.id)
    t3 = tm.create(title="无关任务")  # 不关联该目标
    tm.complete(t1.id)

    assert gm.auto_progress(goal.id) == (1, 2)
    assert gm.effective_progress(goal.id) == 50
    engine.dispose()


def test_manual_progress_uses_stored(tmp_path):
    """manual 模式：进度 = 存储值（用户自调）。"""
    engine = create_db_engine(tmp_path / "g.db")
    init_db(engine)
    factory = create_session_factory(engine)
    gm = GoalManager(factory)

    goal = gm.create(name="手动目标", progress_mode="manual")
    gm.set_progress(goal.id, 40)
    assert gm.effective_progress(goal.id) == 40
    engine.dispose()


def test_auto_progress_no_tasks(tmp_path):
    """auto 模式无关联任务：0%（不凭空增长）。"""
    engine = create_db_engine(tmp_path / "g.db")
    init_db(engine)
    factory = create_session_factory(engine)
    gm = GoalManager(factory)

    goal = gm.create(name="空目标", progress_mode="auto")
    assert gm.auto_progress(goal.id) == (0, 0)
    assert gm.effective_progress(goal.id) == 0
    engine.dispose()


def test_create_invalid_progress_mode(tmp_path):
    """非法进度模式拒绝创建。"""
    engine = create_db_engine(tmp_path / "g.db")
    init_db(engine)
    factory = create_session_factory(engine)
    gm = GoalManager(factory)
    try:
        gm.create(name="x", progress_mode="bad")
        raised = False
    except ValueError:
        raised = True
    assert raised
    engine.dispose()
