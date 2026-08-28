"""配置管理：加载 config.yaml 并绑定为类型化配置对象。

优先级：代码内置默认值 < config/config.yaml < 环境变量（预留）。
config.yaml 不存在时自动从 config.example.yaml 复制生成，保证首次运行可用。

设计要点：
- load_config() 为纯函数（可传入路径），便于单元测试；
- 未知配置键被忽略（白名单绑定），避免拼写错误导致崩溃；
- 数据库路径支持相对项目根目录解析。
"""
from __future__ import annotations

import copy
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from core.paths import PROJECT_ROOT, app_data_dir, resource_dir  # noqa: F401  # 兼容导出 PROJECT_ROOT

# 配置路径：开发模式位于项目根；打包后 config.yaml 落在 %APPDATA%/Lumi（可写），
# 示例配置随包只读（解包目录），首次运行自动复制生成 config.yaml。
DEFAULT_CONFIG_PATH = app_data_dir() / "config" / "config.yaml"
EXAMPLE_CONFIG_PATH = resource_dir() / "config" / "config.example.yaml"

# 内置默认值（与 config/config.example.yaml 保持一致）
DEFAULT_CONFIG: dict[str, Any] = {
    "app": {
        "name": "Lumi",
        "language": "zh-CN",
        "theme": "dark",
        "always_on_top": False,
        "tray_enabled": True,
        "show_pet": True,
        "font_family": "lumi",
        "font_scale": 1.0,
        "last_active_date": None,
    },
    "database": {
        "path": "database/assistant.db",
    },
    "reminder": {
        "scan_interval_seconds": 15,
        "sound_enabled": True,
        "default_offset_minutes": 0,
    },
    "pomodoro": {
        "focus_min": 25,
        "short_break_min": 5,
        "long_break_min": 15,
        "long_break_interval": 4,
    },
    "ai": {
        "provider": "deepseek",
        "base_url": "https://api.deepseek.com",
        "api_key": "",
        "model": "deepseek-chat",
    },
    "today": {
        "modules": ["stats", "tasks", "highlights", "goals", "focus", "notes", "plan", "tip"],
    },
}


@dataclass
class AppConfig:
    """应用级配置。"""

    name: str = "Lumi"
    language: str = "zh-CN"
    theme: str = "dark"
    always_on_top: bool = False
    tray_enabled: bool = True
    show_pet: bool = True  # 启动时显示猫咪 AI 桌宠
    # V2.1 字体：lumi=思源黑体+Inter / system=系统默认；font_scale=字号缩放(1.0=100%)
    font_family: str = "lumi"
    font_scale: float = 1.0
    # 内部字段：上次活跃日（DayManager 读写，设置页不展示）
    last_active_date: Optional[str] = None


@dataclass
class DatabaseConfig:
    """数据库配置。"""

    path: str = "database/assistant.db"

    @property
    def resolved_path(self) -> Path:
        """解析为绝对路径（相对路径基于应用数据目录）。

        开发模式即项目根目录；打包后为 %APPDATA%/Lumi，保证数据库可写且持久。
        """
        p = Path(self.path)
        return p if p.is_absolute() else app_data_dir() / p


@dataclass
class ReminderConfig:
    """提醒系统配置。"""

    scan_interval_seconds: int = 15
    sound_enabled: bool = True
    default_offset_minutes: int = 0


@dataclass
class PomodoroConfig:
    """番茄钟设置（PomodoroView 读写）。"""

    focus_min: int = 25            # 专注时长（分）
    short_break_min: int = 5       # 短休息（分）
    long_break_min: int = 15       # 长休息（分）
    long_break_interval: int = 4   # 每 N 个番茄后长休


@dataclass
class AIConfig:
    """AI 接口配置（Phase 2 启用）。"""

    provider: str = "deepseek"
    base_url: str = "https://api.deepseek.com"
    api_key: str = ""
    model: str = "deepseek-chat"


# 今日页可自定义的模块 id（与 TodayView 渲染一一对应）
DEFAULT_TODAY_MODULES = (
    "stats", "tasks", "highlights", "goals", "focus", "notes", "plan", "tip",
)


@dataclass
class TodayConfig:
    """今日页布局配置（TodayView 读写）。"""

    modules: list[str] = field(default_factory=lambda: list(DEFAULT_TODAY_MODULES))


@dataclass
class Config:
    """全局配置根对象。"""

    app: AppConfig = field(default_factory=AppConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    reminder: ReminderConfig = field(default_factory=ReminderConfig)
    pomodoro: PomodoroConfig = field(default_factory=PomodoroConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    today: TodayConfig = field(default_factory=TodayConfig)


def _deep_merge(base: dict, override: dict) -> dict:
    """递归合并字典：override 中的值覆盖 base（不修改原对象）。"""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _bind_section(cls: type, data: dict | None) -> Any:
    """按 dataclass 字段白名单绑定配置节，忽略未知键。"""
    if not data:
        return cls()
    known = {
        f.name: data[f.name]
        for f in cls.__dataclass_fields__.values()
        if f.name in data
    }
    return cls(**known)


def load_config(path: Path | str | None = None) -> Config:
    """加载配置。

    :param path: 配置文件路径；缺省使用 config/config.yaml。
                 文件不存在时自动从 example 复制生成。
    :return: 类型化 Config 对象。
    """
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        if EXAMPLE_CONFIG_PATH.exists():
            shutil.copy(EXAMPLE_CONFIG_PATH, cfg_path)
        raw: dict = {}
    else:
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}

    merged = _deep_merge(DEFAULT_CONFIG, raw)
    return Config(
        app=_bind_section(AppConfig, merged.get("app")),
        database=_bind_section(DatabaseConfig, merged.get("database")),
        reminder=_bind_section(ReminderConfig, merged.get("reminder")),
        pomodoro=_bind_section(PomodoroConfig, merged.get("pomodoro")),
        ai=_bind_section(AIConfig, merged.get("ai")),
        today=_bind_section(TodayConfig, merged.get("today")),
    )


def save_config(
    config: Config,
    path: Path | str | None = None,
    sections: tuple[str, ...] | None = None,
) -> None:
    """把配置写回 yaml 文件。

    以现有文件为基础深合并，保留用户手动添加的未知字段。

    :param sections: 仅持久化这些顶层节（如 ("app", "reminder")）；None 表示全量。
                     传入时不会覆盖未列出的节（例如 ai 节的手工填写的 api_key）。
    """
    from dataclasses import asdict

    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    raw: dict = {}
    if cfg_path.exists():
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    if sections is None:
        update = asdict(config)
    else:
        # 仅选中节，避免覆盖未指定节（防止清空用户手工填写的 api_key 等）
        update = {
            sec: asdict(getattr(config, sec))
            for sec in sections
            if hasattr(config, sec)
        }
    merged = _deep_merge(raw, update)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        yaml.safe_dump(merged, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
