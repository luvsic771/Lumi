"""中文时间短语解析（纯函数，无 GUI/DB 依赖）。

支持语法：
- 绝对时间：下午3点 / 晚上8点 / 上午9点30分 / 3点半 / 凌晨2点 / 午夜12点
- 日期词：今天 / 明天 / 后天 / 大后天（可组合：明天下午3点）
- 相对时间：30分钟后 / 半小时后 / 2小时后 / 3天后
- 仅日期：明天（默认当天 09:00）

从完整句子提取提醒信息的入口是 extract_reminder()，
例如 "下午3点提醒我学习Redis" -> ReminderInfo(content="学习Redis", remind_at=15:00)。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

# ---------- 中文数字 ----------
_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_TENS = {"十": 10, "二十": 20, "三十": 30}


def cn_to_int(text: str) -> int | None:
    """中文数字转整数；不支持则返回 None。

    支持：一~九、十、十一~十九、二十、二十一~九十九。
    """
    if not text:
        return None
    if text in _CN_DIGITS:
        return _CN_DIGITS[text]
    if text in _CN_TENS:
        return _CN_TENS[text]
    if "十" in text:
        head, _, tail = text.partition("十")
        tens = _CN_DIGITS.get(head, 1) if head else 1
        ones = _CN_DIGITS.get(tail, 0) if tail else 0
        value = tens * 10 + ones
        return value if 0 <= value <= 99 else None
    return None


def _to_int(text: str) -> int | None:
    """阿拉伯数字或中文数字统一转 int。"""
    if text is None:
        return None
    if text.isdigit():
        return int(text)
    return cn_to_int(text)


# ---------- 时间短语正则 ----------
# 日期 + 时段 + 时 + 分（"半"=30分）
_TIME_RE = re.compile(
    r"(?P<date>今天|明天|后天|大后天)?"
    r"\s*(?P<period>凌晨|早上|上午|中午|下午|傍晚|晚上|夜里|午夜|半夜)?"
    r"\s*(?P<hour>\d{1,2}|[零一二两三四五六七八九十]+)\s*点"
    r"(?:\s*(?P<half>半)|\s*(?P<minute>\d{1,2}|[零一二两三四五六七八九十]+)\s*分?)?"
)

# 相对时间："后" 必填，避免误伤 "健身30分钟" 这类内容
_REL_RE = re.compile(
    r"(?P<n>\d{1,2}|[一二两三四五六七八九十]+|半)\s*"
    r"(?P<unit>分钟|小时|天)\s*后"
)

# 仅日期（无具体时间）
_DATE_ONLY_RE = re.compile(r"(今天|明天|后天|大后天)$")

# 提醒内容清洗：去掉开头语气/动作词
_CLEAN_RE = re.compile(r"^(请提醒我|提醒我|记得提醒我|请帮我|帮我|提醒|请|记得|让我)")

# 时段 -> 小时区间 [start, end]（end 不闭合），仅用于文档说明
_PERIODS = {
    "凌晨": (0, 6),
    "早上": (5, 9),
    "上午": (6, 12),
    "中午": (11, 14),
    "下午": (12, 19),
    "傍晚": (17, 20),
    "晚上": (18, 24),
    "夜里": (21, 24),
    "午夜": (23, 24),
    "半夜": (23, 24),
}

_DATE_OFFSET = {"今天": 0, "明天": 1, "后天": 2, "大后天": 3}

# 仅日期时的默认提醒时间
_DEFAULT_HOUR = 9
_DEFAULT_MINUTE = 0


@dataclass
class ReminderInfo:
    """从句子中提取出的提醒信息。"""

    content: str | None     # 提醒内容（可为空）
    remind_at: datetime     # 提醒时间


def _adjust_period(base_hour: int, period: str | None) -> tuple[int, int]:
    """按时段语义调整小时，返回 (hour, day_offset)。

    规则（按自然语义分组）：
    - 凌晨/早上/上午/中午：字面小时（上午8点=8:00）；
    - 下午：<12 则 +12（下午3点=15:00），否则字面；
    - 傍晚/晚上/夜里：<12 则 +12（晚上8点=20:00），12 点视为次日 0 点；
    - 午夜/半夜：<12 则 +12（午夜11点=23:00），12 点视为次日 0 点。
    """
    if not period:
        return base_hour, 0
    if period in ("凌晨", "早上", "上午", "中午"):
        return base_hour, 0
    if period == "下午":
        return (base_hour + 12, 0) if base_hour < 12 else (base_hour, 0)
    if period in ("傍晚", "晚上", "夜里", "午夜", "半夜"):
        if base_hour == 12:
            return 0, 1  # 晚上/午夜12点 = 次日0点
        return (base_hour + 12, 0) if base_hour < 12 else (base_hour, 0)
    return base_hour, 0


def _normalize_hour(hour: int) -> tuple[int, int]:
    """归一化 hour，返回 (hour, day_offset)。hour=24 -> 次日0点。"""
    if hour >= 24:
        return hour - 24, 1
    return hour, 0


def parse_absolute_match(match: "re.Match[str]", now: datetime) -> datetime | None:
    """把绝对时间正则匹配解析为 datetime；失败返回 None。"""
    date_text = match.group("date")
    period = match.group("period")
    hour = _to_int(match.group("hour"))
    if hour is None or not 0 <= hour <= 24:
        return None

    minute = 30 if match.group("half") else _to_int(match.group("minute")) or 0
    if not 0 <= minute < 60:
        return None

    hour, day_off = _adjust_period(hour, period)
    hour, hour_day_off = _normalize_hour(hour)
    day_off += hour_day_off
    day_off += _DATE_OFFSET.get(date_text, 0) if date_text else 0

    base = (now + timedelta(days=day_off)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
    # 已过当前时刻 -> 顺延到明天（提醒语义）
    if base <= now:
        base += timedelta(days=1)
    return base


def parse_relative_match(match: "re.Match[str]", now: datetime) -> datetime | None:
    """把相对时间正则匹配解析为 datetime。"""
    n_text = match.group("n")
    if n_text == "半":
        minutes = 30
    else:
        n = _to_int(n_text)
        if n is None or n <= 0:
            return None
        unit = match.group("unit")
        minutes = n * {"分钟": 1, "小时": 60, "天": 24 * 60}[unit]
    return now + timedelta(minutes=minutes)


def parse_reminder_time(text: str, now: datetime | None = None) -> datetime | None:
    """从文本中解析出第一个提醒时间；无法解析返回 None。"""
    now = now or datetime.now()
    for rel in _REL_RE.finditer(text):
        result = parse_relative_match(rel, now)
        if result is not None:
            return result
    for m in _TIME_RE.finditer(text):
        result = parse_absolute_match(m, now)
        if result is not None:
            return result
    # 仅日期词
    m = _DATE_ONLY_RE.search(text.strip())
    if m and _DATE_ONLY_RE.fullmatch(text.strip()):
        base = (now + timedelta(days=_DATE_OFFSET[m.group(1)])).replace(
            hour=_DEFAULT_HOUR, minute=_DEFAULT_MINUTE, second=0, microsecond=0
        )
        if base <= now:
            base += timedelta(days=1)
        return base
    return None


def extract_reminder(text: str, now: datetime | None = None) -> ReminderInfo | None:
    """从自然语句中提取 (内容, 提醒时间)。

    例如：
        "下午3点提醒我学习Redis" -> ("学习Redis", 今天15:00)
        "提醒我明天晚上8点做作业" -> ("做作业", 明天20:00)
        "30分钟后提醒我喝水" -> ("喝水", now+30min)
    无时间信息返回 None。
    """
    now = now or datetime.now()
    candidates: list[tuple[int, int, datetime]] = []

    for m in _REL_RE.finditer(text):
        dt = parse_relative_match(m, now)
        if dt is not None:
            candidates.append((m.start(), m.end(), dt))
    for m in _TIME_RE.finditer(text):
        dt = parse_absolute_match(m, now)
        if dt is not None:
            candidates.append((m.start(), m.end(), dt))

    if not candidates:
        # 仅日期词
        stripped = text.strip()
        m = _DATE_ONLY_RE.fullmatch(stripped)
        if not m:
            return None
        base = (now + timedelta(days=_DATE_OFFSET[m.group(1)])).replace(
            hour=_DEFAULT_HOUR, minute=_DEFAULT_MINUTE, second=0, microsecond=0
        )
        if base <= now:
            base += timedelta(days=1)
        return ReminderInfo(content=None, remind_at=base)

    # 取最早出现的时间短语
    start, end, dt = min(candidates, key=lambda c: c[0])
    content = (text[:start] + " " + text[end:]).strip()
    content = _CLEAN_RE.sub("", content).strip()
    return ReminderInfo(content=content or None, remind_at=dt)
