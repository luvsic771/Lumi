"""主题加载引擎测试：字体族占位替换 + 字号缩放（V2.1）。"""
from core.theme import font_stack, load_qss, scale_qss


def test_font_stack_lumi():
    """Lumi 默认字体：英文 Inter + 中文思源黑体（含 fallback）。"""
    stack = font_stack("lumi")
    assert "Inter" in stack
    assert "Source Han Sans SC" in stack
    assert "Microsoft YaHei UI" in stack  # fallback


def test_font_stack_system():
    """系统默认字体：Segoe UI + 微软雅黑。"""
    stack = font_stack("system")
    assert "Segoe UI" in stack
    assert "Inter" not in stack


def test_scale_qss_scales_font_sizes():
    """font-size 按比例缩放（四舍五入）。"""
    qss = "QLabel { font-size: 14px; } QLabel#x { font-size: 12px; }"
    out = scale_qss(qss, 1.3)
    assert "font-size: 18px" in out   # 14 * 1.3 = 18.2 -> 18
    assert "font-size: 16px" in out   # 12 * 1.3 = 15.6 -> 16


def test_scale_qss_noop_at_100():
    """1.0 缩放不改变 QSS。"""
    qss = "QLabel { font-size: 14px; }"
    assert scale_qss(qss, 1.0) == qss


def test_scale_qss_minimum_floor():
    """缩放后字号下限 8px（防止过小不可读）。"""
    qss = "QWidget { font-size: 8px; }"
    out = scale_qss(qss, 0.5)
    assert "font-size: 8px" in out


def test_load_qss_replaces_font_placeholder():
    """load_qss 替换占位符并注入字体族。"""
    qss = load_qss(font_family="lumi", font_scale=1.0)
    assert "%FONT_STACK%" not in qss
    assert "Inter" in qss
    assert "font-size: 13px" in qss  # 基准字号存在


def test_load_qss_applies_scale():
    """load_qss 应用缩放（120% 时基准 13px -> 16px）。"""
    qss = load_qss(font_scale=1.2)
    assert "font-size: 16px" in qss  # 基准 13px * 1.2 -> 16px（缩放生效）
    assert "%FONT_STACK%" not in qss
