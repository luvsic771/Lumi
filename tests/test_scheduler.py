"""调度器单元测试：tick 触发跨天检测 + 提醒扫描 + 跨天回调（offscreen）。"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtWidgets import QApplication

from core.scheduler import ReminderScheduler


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


class FakeDayManager:
    def __init__(self, result=None):
        self._result = result
        self.calls = 0

    def ensure_today(self):
        self.calls += 1
        return self._result


class FakeService:
    def __init__(self):
        self.scans = 0

    def scan(self):
        self.scans += 1


def test_tick_runs_day_check_and_scan(qt_app):
    """每次 tick 先做跨天检测再做提醒扫描。"""
    day = FakeDayManager()
    service = FakeService()
    scheduler = ReminderScheduler(service, 1000, day_manager=day)
    scheduler.scan_now()
    assert day.calls == 1
    assert service.scans == 1


def test_tick_without_day_manager_still_scans(qt_app):
    """未配置 DayManager 时仅做提醒扫描（向后兼容）。"""
    service = FakeService()
    scheduler = ReminderScheduler(service, 1000)
    scheduler.scan_now()
    assert service.scans == 1


def test_day_changed_calls_callback(qt_app):
    """跨天（ensure_today 返回信息）时触发 on_day_changed 回调。"""
    day = FakeDayManager(result={"old_date": "2026-08-28", "new_date": "2026-08-29"})
    service = FakeService()
    infos = []
    scheduler = ReminderScheduler(
        service, 1000, day_manager=day, on_day_changed=infos.append
    )
    scheduler.scan_now()
    assert infos == [{"old_date": "2026-08-28", "new_date": "2026-08-29"}]


def test_no_day_change_no_callback(qt_app):
    """未跨天（返回 None）不触发回调。"""
    day = FakeDayManager(result=None)
    service = FakeService()
    infos = []
    scheduler = ReminderScheduler(
        service, 1000, day_manager=day, on_day_changed=infos.append
    )
    scheduler.scan_now()
    assert infos == []
    assert day.calls == 1
