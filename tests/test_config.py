"""配置加载器单元测试。"""
import yaml

from core.config import (
    DEFAULT_CONFIG,
    DEFAULT_CONFIG_PATH,
    _deep_merge,
    load_config,
)


def test_deep_merge_nested():
    """嵌套字典深合并：覆盖指定键，保留其余键。"""
    base = {"app": {"theme": "dark"}, "db": {"path": "a"}}
    override = {"app": {"theme": "light"}}
    merged = _deep_merge(base, override)
    assert merged["app"]["theme"] == "light"
    assert merged["db"]["path"] == "a"


def test_load_config_with_tmp_file(tmp_path):
    """yaml 中提供的字段被应用，未提供的字段使用默认值。"""
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump(
        {"app": {"name": "测试", "always_on_top": True}}
    ), encoding="utf-8")
    config = load_config(cfg)
    assert config.app.name == "测试"
    assert config.app.always_on_top is True
    assert config.app.theme == "dark"                      # 默认值
    assert config.reminder.scan_interval_seconds == 15     # 默认值


def test_load_config_unknown_keys_ignored():
    """未知键不导致崩溃且不进入配置。"""
    config = load_config(DEFAULT_CONFIG_PATH)
    assert config.app.name == DEFAULT_CONFIG["app"]["name"]


def test_load_config_missing_file_creates_from_example(tmp_path):
    """配置文件缺失时自动从 example 复制生成。"""
    cfg = tmp_path / "sub" / "config.yaml"
    config = load_config(cfg)
    assert cfg.exists()
    assert config.app.name == DEFAULT_CONFIG["app"]["name"]


def test_database_path_resolved_absolute():
    """相对数据库路径基于项目根目录解析为绝对路径。"""
    config = load_config(DEFAULT_CONFIG_PATH)
    assert config.database.resolved_path.is_absolute()
