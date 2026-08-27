"""路径解析：兼容开发模式与 PyInstaller 冻结模式。

设计要点（Phase 5 发布打包）：
- 开发模式：资源与用户数据均位于项目根目录（与 Phase 1-4 行为完全一致）；
- 冻结模式（PyInstaller 打包后）：
  * 只读资源（QSS 主题、config.example.yaml）位于解包目录 sys._MEIPASS
    （onedir 布局为 dist/Lumi/_internal），只读不写；
  * 用户数据（config.yaml、SQLite 数据库）位于 %APPDATA%/Lumi，
    避免写入安装目录或临时解包目录导致权限失败/数据丢失。

用法示例::

    from core.paths import app_data_dir, resource_dir
    cfg = app_data_dir() / "config" / "config.yaml"       # 可写
    qss = resource_dir() / "gui" / "theme" / "dark.qss"   # 只读资源
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# 项目根目录：core/paths.py -> Lumi/
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    """是否运行在 PyInstaller 打包产物中（sys.frozen 由 PyInstaller 注入）。"""
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """只读打包资源根目录。

    冻结模式返回 PyInstaller 解包目录（onedir 为 _internal）；
    开发模式返回项目根目录。
    """
    if is_frozen():
        bundle = getattr(sys, "_MEIPASS", None)
        if bundle:
            return Path(bundle)
    return PROJECT_ROOT


def app_data_dir() -> Path:
    """用户可写数据根目录。

    冻结模式返回 %APPDATA%/Lumi（首次运行自动创建 config/ 与 database/）；
    开发模式返回项目根目录（保持历史行为，测试零影响）。
    """
    if is_frozen():
        base = os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "Lumi"
    return PROJECT_ROOT
