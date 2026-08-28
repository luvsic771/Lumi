"""配置加载器单元测试。"""
import yaml

from core.config import (
    DEFAULT_CONFIG,
    DEFAULT_CONFIG_PATH,
    _deep_merge,
    load_config,
    save_config,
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


def test_save_config_roundtrip(tmp_path):
    """save_config 写回后可被 load_config 读回，且保留未知字段。"""
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump(
        {"app": {"name": "Lumi"}, "user_custom": {"note": "保留我"}}
    ), encoding="utf-8")

    config = load_config(cfg)
    config.app.always_on_top = True
    config.reminder.sound_enabled = False
    save_config(config, cfg)

    loaded = load_config(cfg)
    assert loaded.app.always_on_top is True
    assert loaded.reminder.sound_enabled is False
    # 未知字段保留
    raw = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert raw["user_custom"]["note"] == "保留我"


def test_save_config_sections_preserve_other_sections(tmp_path):
    """save_config 指定 sections 时不覆盖未指定的节（保护 api_key 等）。"""
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump(
        {"ai": {"api_key": "sk-用户真实key", "model": "deepseek-chat"}}
    ), encoding="utf-8")

    config = load_config(cfg)
    config.app.always_on_top = True
    save_config(config, cfg, sections=("app",))

    raw = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert raw["app"]["always_on_top"] is True
    # ai 节未被覆盖，api_key 保留
    assert raw["ai"]["api_key"] == "sk-用户真实key"


def test_app_font_defaults():
    """V2.1 字体配置默认值。"""
    config = load_config(DEFAULT_CONFIG_PATH)
    assert config.app.font_family == "lumi"
    assert config.app.font_scale == 1.0


def test_app_font_roundtrip(tmp_path):
    """字体设置写回后可读回。"""
    cfg = tmp_path / "config.yaml"
    cfg.write_text("app:\n  name: Lumi\n", encoding="utf-8")
    config = load_config(cfg)
    config.app.font_family = "system"
    config.app.font_scale = 1.2
    save_config(config, cfg, sections=("app",))
    loaded = load_config(cfg)
    assert loaded.app.font_family == "system"
    assert loaded.app.font_scale == 1.2
