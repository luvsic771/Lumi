"""主题加载引擎（V2.1）：读取 QSS 并按用户设置替换字体族 / 缩放字号。

字体系统升级：
- 中文：思源黑体（Source Han Sans SC / Noto Sans SC / 思源黑体）
- 英文：Inter
- fallback：微软雅黑 / Segoe UI（系统未安装时保证不崩坏）
- 支持字体大小缩放（80%-130%，保存后重启生效）与字体选择（Lumi 默认 / 系统默认）。

dark.qss 中 `font-family: %FONT_STACK%` 为占位符，由本模块按用户配置替换；
`font-size: Npx` 按 font_scale 等比缩放（下限 8px，防止过小不可读）。
"""
from __future__ import annotations

import re
from typing import Match

from core.paths import resource_dir
from gui.theme import tokens

THEME_DIR = resource_dir() / "gui" / "theme"

_FONT_SIZE_RE = re.compile(r"font-size:\s*(\d+)px")


def font_stack(font_family: str) -> str:
    """按用户选择返回字体族堆栈（lumi=思源黑体+Inter，system=系统默认）。"""
    if font_family == "system":
        return tokens.FONT_STACK_SYSTEM
    return tokens.FONT_STACK_LUMI


def scale_qss(qss: str, scale: float) -> str:
    """按比例缩放 QSS 中所有 font-size: Npx（下限 8px）。"""
    if scale <= 0 or abs(scale - 1.0) < 1e-6:
        return qss

    def repl(match: Match[str]) -> str:
        size = max(8, round(int(match.group(1)) * scale))
        return f"font-size: {size}px"

    return _FONT_SIZE_RE.sub(repl, qss)


def load_qss(
    theme: str = "dark",
    font_family: str = "lumi",
    font_scale: float = 1.0,
) -> str:
    """加载主题 QSS：替换字体族占位 + 缩放字号。

    :param theme: dark / light（未知回退 dark）
    :param font_family: lumi（思源黑体+Inter）/ system（系统默认）
    :param font_scale: 字号缩放比例（1.0 = 100%）
    """
    name = theme if theme in ("dark", "light") else "dark"
    qss_path = THEME_DIR / f"{name}.qss"
    qss = qss_path.read_text(encoding="utf-8")
    qss = qss.replace("%FONT_STACK%", font_stack(font_family))
    return scale_qss(qss, font_scale)
