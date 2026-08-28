"""Lumi 全局主题色板（V2.1 单一语义色来源）。

所有页面颜色统一引用本表：
- QSS（gui/theme/dark.qss）直接写入对应色值；
- 代码内联颜色（自绘控件等）import 本表常量。

修改主题时只需改这里 + dark.qss，实现统一换肤。

语义体系（V2.1）：
- 品牌：蓝紫 Primary（主操作/品牌）
- 暖阳 Warm（欢迎/亮点/Lumi 人格）—— 不滥用
- 活力绿 Green（完成/进行中/正向状态）
- 层级：Background < Surface < Card < Elevated
- 文字：Primary / Secondary / Tertiary / Disabled
- 状态：Success / Warning / Danger
"""
from __future__ import annotations

# ---- 层级背景 ----
BG = "#12141F"          # Level 0：应用背景（最底层）
SURFACE = "#171B27"     # Level 1：内容区域 / 侧栏
CARD = "#1D2233"        # Level 2：卡片
CARD_HOVER = "#232A40"  # 卡片悬停
ELEVATED = "#262C42"    # Level 3：弹层 / 下拉 / 高亮
BORDER = "#2A3047"      # 细边框（少用，优先背景/圆角区分）

# ---- 语义色 ----
PRIMARY = "#7C8CF8"     # 蓝紫：品牌 / 主要操作
PRIMARY_STRONG = "#4A6CF7"  # 主操作按钮底
PRIMARY_SOFT = "#8B9CF8"    # 强调文字 / 选中
WARM = "#F6C85F"        # 暖阳：欢迎 / 亮点 / Lumi 人格（克制使用）
GREEN = "#4ADE80"       # 活力绿：完成 / 进行中 / 正向状态

# ---- 文字层级（对比度优先，主内容必须清晰） ----
TEXT_PRIMARY = "#EDEFF7"    # 最重要文字（任务名/时间/进度/按钮）
TEXT_SECONDARY = "#B8BFD6"  # 说明信息（辅助文字，但仍清晰）
TEXT_TERTIARY = "#8A91A8"   # 弱提示（弱化但不失焦）
TEXT_DISABLED = "#5A6178"   # 不可用

# ---- 状态色 ----
SUCCESS = GREEN
WARNING = "#F5A623"
DANGER = "#E5484D"

# ---- 字体（V2.1）----
# 中文：思源黑体（Source Han Sans SC / Noto Sans SC / 思源黑体）
# 英文：Inter
# fallback：微软雅黑 / Segoe UI（系统未安装时保证不崩坏）
FONT_STACK_LUMI = (
    '"Inter", "Source Han Sans SC", "Noto Sans SC", "思源黑体", '
    '"Microsoft YaHei UI", "Segoe UI", sans-serif'
)
FONT_STACK_SYSTEM = '"Segoe UI", "Microsoft YaHei UI", sans-serif'
