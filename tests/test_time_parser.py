"""时间解析器单元测试。"""
from datetime import datetime

from core.time_parser import (
    cn_to_int,
    extract_reminder,
    parse_reminder_time,
)

# 固定"现在"时间用于确定性测试
NOW = datetime(2025, 3, 20, 10, 0, 0)  # 2025-03-20 10:00 星期四


# ---------- 中文数字 ----------
def test_cn_to_int():
    assert cn_to_int("三") == 3
    assert cn_to_int("十") == 10
    assert cn_to_int("十二") == 12
    assert cn_to_int("二十三") == 23
    assert cn_to_int("两") == 2
    assert cn_to_int("九十九") == 99
    assert cn_to_int("零") == 0
    assert cn_to_int("abc") is None


# ---------- 绝对时间 ----------
def test_absolute_afternoon():
    """下午3点 -> 15:00。"""
    assert parse_reminder_time("下午3点", NOW) == datetime(2025, 3, 20, 15, 0)


def test_absolute_evening():
    """晚上8点 -> 20:00。"""
    assert parse_reminder_time("晚上8点", NOW) == datetime(2025, 3, 20, 20, 0)


def test_absolute_morning_minutes():
    """上午9点30分 -> 9:30（now 10:00 已过，顺延明天）。"""
    assert parse_reminder_time("上午9点30分", NOW) == datetime(2025, 3, 21, 9, 30)


def test_absolute_half():
    """3点半 -> 3:30（无时段按字面，已过顺延明天）。"""
    assert parse_reminder_time("3点半", NOW) == datetime(2025, 3, 21, 3, 30)


def test_absolute_past_time_rolls_to_tomorrow():
    """今天上午8点已过（now=10:00）-> 明天8点。"""
    assert parse_reminder_time("上午8点", NOW) == datetime(2025, 3, 21, 8, 0)


def test_absolute_chinese_digits():
    """中文数字时间：下午三点。"""
    assert parse_reminder_time("下午三点", NOW) == datetime(2025, 3, 20, 15, 0)


def test_absolute_midnight():
    """午夜12点 -> 次日 0:00。"""
    assert parse_reminder_time("午夜12点", NOW) == datetime(2025, 3, 21, 0, 0)


def test_absolute_early_morning():
    """凌晨2点 -> 明天 2:00（now 10:00 已过）。"""
    assert parse_reminder_time("凌晨2点", NOW) == datetime(2025, 3, 21, 2, 0)


# ---------- 日期词 ----------
def test_with_date_word():
    """明天上午10点 -> 明天10:00。"""
    assert parse_reminder_time("明天上午10点", NOW) == datetime(2025, 3, 21, 10, 0)


def test_date_only_word():
    """仅"明天" -> 明天 9:00。"""
    assert parse_reminder_time("明天", NOW) == datetime(2025, 3, 21, 9, 0)


def test_day_after_tomorrow():
    """后天 -> 9:00。"""
    assert parse_reminder_time("后天", NOW) == datetime(2025, 3, 22, 9, 0)


# ---------- 相对时间 ----------
def test_relative_minutes():
    assert parse_reminder_time("30分钟后", NOW) == datetime(2025, 3, 20, 10, 30)


def test_relative_half_hour():
    assert parse_reminder_time("半小时后", NOW) == datetime(2025, 3, 20, 10, 30)


def test_relative_hours():
    assert parse_reminder_time("2小时后", NOW) == datetime(2025, 3, 20, 12, 0)


def test_relative_days():
    assert parse_reminder_time("3天后", NOW) == datetime(2025, 3, 23, 10, 0)


def test_no_time_returns_none():
    assert parse_reminder_time("记得买牛奶", NOW) is None


# ---------- 句子提取 ----------
def test_extract_classic():
    """下午3点提醒我学习Redis -> (学习Redis, 15:00)。"""
    info = extract_reminder("下午3点提醒我学习Redis", NOW)
    assert info is not None
    assert info.content == "学习Redis"
    assert info.remind_at == datetime(2025, 3, 20, 15, 0)


def test_extract_time_first():
    """提醒我明天晚上8点做作业 -> (做作业, 明天20:00)。"""
    info = extract_reminder("提醒我明天晚上8点做作业", NOW)
    assert info is not None
    assert info.content == "做作业"
    assert info.remind_at == datetime(2025, 3, 21, 20, 0)


def test_extract_relative():
    """30分钟后提醒我喝水 -> (喝水, 10:30)。"""
    info = extract_reminder("30分钟后提醒我喝水", NOW)
    assert info is not None
    assert info.content == "喝水"
    assert info.remind_at == datetime(2025, 3, 20, 10, 30)


def test_extract_no_content():
    """下午3点提醒我 -> 内容为空。"""
    info = extract_reminder("下午3点提醒我", NOW)
    assert info is not None
    assert info.content is None
    assert info.remind_at == datetime(2025, 3, 20, 15, 0)


def test_extract_no_time():
    """无时间信息返回 None。"""
    assert extract_reminder("记得买牛奶", NOW) is None


def test_extract_uses_earliest_time():
    """多个时间短语取最先出现者。"""
    info = extract_reminder("下午3点开会，晚上8点吃饭", NOW)
    assert info is not None
    assert info.remind_at == datetime(2025, 3, 20, 15, 0)
    assert info.content == "开会，晚上8点吃饭"
