"""GUI 层与 service 接口的兼容辅助函数。

V2 契约扩展了部分 service 接口（如 TaskManager.list/create 增加
``date/tags/goal_id``；新增 DayManager / GoalManager）。Development 子代理
并行改造 core 层，可能尚未同步完成，因此 UI 层用本模块安全降级：

- ``call_with_supported``：调用函数时仅传入其签名支持的 kwargs，避免
  ``TypeError`` 崩溃，使同一 UI 可在旧/新两版接口下独立运行与测试；
- ``is_task_completed / is_task_active``：以字符串值判断任务状态，
  避免耦合真实 ORM 枚举（旧 ``TaskStatus`` 或 V2 迁移后的字段）。
"""
from __future__ import annotations

import inspect


def call_with_supported(func, **kwargs):
    """调用 ``func``，仅传入其签名支持的 kwargs（按关键字过滤）。

    兼容三种情形：

    - 函数带 ``**kwargs``：原样传入；
    - 新签名已扩展（含新参数）：全部传入；
    - 旧签名未扩展（缺新参数）：自动丢弃不支持的参数，安全降级。

    签名解析失败（如部分内建对象）时保守地以无参调用。
    """
    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):
        return func()
    params = sig.parameters
    has_var_kw = any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
    )
    if has_var_kw:
        return func(**kwargs)
    supported = {k: v for k, v in kwargs.items() if k in params}
    return func(**supported)


def is_task_completed(task) -> bool:
    """判断任务是否已完成（兼容枚举/字符串/中文状态）。"""
    status = getattr(task, "status", None)
    if status is None:
        return False
    value = getattr(status, "value", status)
    return str(value).lower() in ("completed", "已完成")


def is_task_active(task) -> bool:
    """判断任务是否未完成（待办/进行中）。"""
    status = getattr(task, "status", None)
    if status is None:
        return True
    value = getattr(status, "value", status)
    return str(value).lower() in ("pending", "in_progress", "待办", "进行中")


def task_tags(task) -> list[str]:
    """解析任务标签字符串为列表（逗号分隔，去空）。"""
    raw = getattr(task, "tags", "") or ""
    if not isinstance(raw, str):
        return []
    return [t.strip() for t in raw.split(",") if t.strip()]
