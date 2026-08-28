"""跨天管理（DayManager）单元测试。"""
import pytest

from core.config import Config
from core.database import create_db_engine, create_session_factory, init_db
from core.day_manager import DayManager
from core.models import TaskStatus
from core.task_manager import TaskManager


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """临时库 + 隔离配置写盘（重定向 save_config 目标）。"""
    engine = create_db_engine(tmp_path / "day.db")
    init_db(engine)
    factory = create_session_factory(engine)
    config = Config()
    # 隔离写盘：避免 ensure_today 污染真实 config.yaml
    monkeypatch.setattr("core.config.DEFAULT_CONFIG_PATH", tmp_path / "config.yaml")
    day = DayManager(factory, config)
    yield day, TaskManager(factory), config, engine
    engine.dispose()


def _fix_date(monkeypatch, value: str):
    """把 DayManager / TaskManager 的归属日来源固定为 value。"""
    monkeypatch.setattr("core.day_manager._today_str", lambda: value)
    monkeypatch.setattr("core.task_manager._today_str", lambda: value)


# ---- 归属日 ----
def test_today_returns_iso(env, monkeypatch):
    day, _, _, _ = env
    _fix_date(monkeypatch, "2026-03-05")
    assert day.today() == "2026-03-05"


def test_last_active_date_default_none(env, monkeypatch):
    day, _, config, _ = env
    assert day.last_active_date() is None
    config.app.last_active_date = "2026-01-01"
    assert day.last_active_date() == "2026-01-01"


# ---- 跨天检测 ----
def test_ensure_initializes_first_run(env, monkeypatch):
    """首次运行：初始化 last_active_date，不算跨天事件。"""
    day, _, config, _ = env
    _fix_date(monkeypatch, "2026-01-01")
    assert day.ensure_today() is None
    assert config.app.last_active_date == "2026-01-01"
    # 配置已持久化到隔离的 config.yaml
    from core.config import DEFAULT_CONFIG_PATH

    assert DEFAULT_CONFIG_PATH.exists()


def test_ensure_cross_day(env, monkeypatch):
    """跨天：更新 last_active_date 并返回变化字典。"""
    day, _, config, _ = env
    config.app.last_active_date = "2026-01-01"
    _fix_date(monkeypatch, "2026-01-04")
    result = day.ensure_today()
    assert result == {"old_date": "2026-01-01", "new_date": "2026-01-04"}
    assert config.app.last_active_date == "2026-01-04"


def test_ensure_not_cross_day(env, monkeypatch):
    """未跨天：返回 None，last_active_date 不变。"""
    day, _, config, _ = env
    config.app.last_active_date = "2026-01-04"
    _fix_date(monkeypatch, "2026-01-04")
    assert day.ensure_today() is None
    assert config.app.last_active_date == "2026-01-04"


def test_ensure_consecutive_days(env, monkeypatch):
    """连续多天：逐日产生跨天事件并推进 last_active_date。"""
    day, _, config, _ = env
    # 首日初始化
    _fix_date(monkeypatch, "2026-01-01")
    assert day.ensure_today() is None
    assert config.app.last_active_date == "2026-01-01"
    # 次/三日各跨一天
    _fix_date(monkeypatch, "2026-01-02")
    assert day.ensure_today() == {"old_date": "2026-01-01", "new_date": "2026-01-02"}
    _fix_date(monkeypatch, "2026-01-03")
    assert day.ensure_today() == {"old_date": "2026-01-02", "new_date": "2026-01-03"}
    assert config.app.last_active_date == "2026-01-03"


# ---- 未完成与顺延 ----
def test_pending_by_date_statuses(env, monkeypatch):
    """pending_by_date 仅含未完成任务。"""
    day, task_mgr, _, _ = env
    a = task_mgr.create(title="待办A", date="2025-01-01")
    b = task_mgr.create(title="进行中B", date="2025-01-01")
    c = task_mgr.create(title="已完成C", date="2025-01-01")
    d = task_mgr.create(title="已取消D", date="2025-01-01")
    task_mgr.complete(c.id)
    task_mgr.set_status(d.id, TaskStatus.CANCELLED)
    ids = {t.id for t in day.pending_by_date("2025-01-01")}
    assert ids == {a.id, b.id}


def test_carry_forward_keeps_original(env, monkeypatch):
    """顺延：复制为新今日任务，原任务保留。"""
    day, task_mgr, _, _ = env
    original = task_mgr.create(title="顺延我", content="内容", category="学习",
                               priority=1, tags="学习,重要", date="2025-01-01")
    _fix_date(monkeypatch, "2026-05-05")
    new_task = day.carry_forward(original.id)

    assert new_task.id != original.id
    assert new_task.date == "2026-05-05"          # 新任务归属今天
    assert new_task.status == TaskStatus.PENDING
    assert new_task.title == "顺延我"
    assert new_task.tags == "学习,重要"
    # 原任务保留且未变
    kept = task_mgr.get(original.id)
    assert kept is not None
    assert kept.date == "2025-01-01"
    assert kept.title == "顺延我"


def test_carry_all_pending(env, monkeypatch):
    """一键顺延：默认/指定日期未完成任务复制到今天，完成的不顺延。"""
    day, task_mgr, _, _ = env
    p1 = task_mgr.create(title="未完成1", date="2025-01-01")
    p2 = task_mgr.create(title="未完成2", date="2025-01-01")
    done = task_mgr.create(title="已完成", date="2025-01-01")
    other = task_mgr.create(title="其他日期", date="2025-01-02")
    task_mgr.complete(done.id)

    _fix_date(monkeypatch, "2026-05-05")
    carried = day.carry_all_pending(date="2025-01-01")

    assert len(carried) == 2
    assert {t.title for t in carried} == {"未完成1", "未完成2"}
    assert all(t.date == "2026-05-05" for t in carried)
    # 原任务仍在原日期（含已完成的那条）
    assert {t.id for t in task_mgr.list_by_date("2025-01-01")} == {p1.id, p2.id, done.id}
    assert done.id not in [t.id for t in carried]
    # 其他日期的任务不受影响
    assert task_mgr.get(other.id) is not None


def test_carry_forward_missing_raises(env, monkeypatch):
    day, _, _, _ = env
    with pytest.raises(ValueError):
        day.carry_forward(9999)
