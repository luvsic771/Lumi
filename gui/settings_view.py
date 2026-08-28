"""设置页：基础设置（启动置顶 / 提醒声音 / 显示桌宠）与应用信息。

修改即时生效并写回 config.yaml（save_config 保留未知字段）。
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app.app_context import AppContext
from core.version import APP_VERSION


class SettingsView(QWidget):
    """设置管理面板（主窗口「设置」页）。"""

    def __init__(
        self,
        context: AppContext,
        on_pet_toggled: Callable[[bool], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.context = context
        self.on_pet_toggled = on_pet_toggled
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 16)
        layout.setSpacing(10)

        title = QLabel("⚙ 设置")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # ---- 通用设置 ----
        general, general_layout = self._make_group("通用")

        self.pin_check = QCheckBox("启动时窗口置顶")
        self.pin_check.setObjectName("SettingCheck")
        self.pin_check.setChecked(self.context.config.app.always_on_top)
        self.pin_check.toggled.connect(self._on_pin_changed)
        general_layout.addWidget(self.pin_check)

        self.sound_check = QCheckBox("提醒时播放提示音")
        self.sound_check.setObjectName("SettingCheck")
        self.sound_check.setChecked(self.context.config.reminder.sound_enabled)
        self.sound_check.toggled.connect(self._on_sound_changed)
        general_layout.addWidget(self.sound_check)

        self.pet_check = QCheckBox("显示桌宠（猫咪 AI 桌宠）")
        self.pet_check.setObjectName("SettingCheck")
        self.pet_check.setToolTip("桌面右下角常驻的猫咪桌宠：可拖拽、点击切换表情、右键呼出菜单")
        self.pet_check.setChecked(self.context.config.app.show_pet)
        self.pet_check.toggled.connect(self._on_pet_changed)
        general_layout.addWidget(self.pet_check)

        hint = QLabel("提示：置顶可随时通过标题栏按钮切换；设置会保存到 config.yaml")
        hint.setObjectName("PageHint")
        hint.setWordWrap(True)
        general_layout.addWidget(hint)
        layout.addWidget(general)

        # ---- 字体与显示（V2.1） ----
        display, display_layout = self._make_group("字体与显示")

        size_row = QHBoxLayout()
        size_row.setSpacing(8)
        size_label = QLabel("字体大小")
        size_label.setObjectName("SettingLabel")
        size_row.addWidget(size_label)
        self.font_scale_combo = QComboBox()
        self.font_scale_combo.setObjectName("FilterCombo")
        for pct in (80, 90, 100, 110, 120, 130):
            self.font_scale_combo.addItem(f"{pct}%", pct)
        current_pct = int(round(self.context.config.app.font_scale * 100))
        idx = self.font_scale_combo.findData(current_pct)
        if idx < 0:
            idx = self.font_scale_combo.findData(100)
        self.font_scale_combo.setCurrentIndex(max(0, idx))
        self.font_scale_combo.currentIndexChanged.connect(self._on_font_scale)
        size_row.addWidget(self.font_scale_combo, 1)
        display_layout.addLayout(size_row)

        family_row = QHBoxLayout()
        family_row.setSpacing(8)
        family_label = QLabel("字体")
        family_label.setObjectName("SettingLabel")
        family_row.addWidget(family_label)
        self.font_family_combo = QComboBox()
        self.font_family_combo.setObjectName("FilterCombo")
        self.font_family_combo.addItem("Lumi 默认（思源黑体 + Inter）", "lumi")
        self.font_family_combo.addItem("系统默认", "system")
        fidx = self.font_family_combo.findData(self.context.config.app.font_family)
        self.font_family_combo.setCurrentIndex(max(0, fidx))
        self.font_family_combo.currentIndexChanged.connect(self._on_font_family)
        family_row.addWidget(self.font_family_combo, 1)
        display_layout.addLayout(family_row)

        font_hint = QLabel("字体与大小设置保存后，重启 Lumi 生效")
        font_hint.setObjectName("PageHint")
        display_layout.addWidget(font_hint)
        layout.addWidget(display)

        # ---- 关于 ----
        about, about_layout = self._make_group("关于")

        for text in (
            f"应用：{self.context.config.app.name} 桌面助手 v{APP_VERSION}",
            f"数据文件：{self.context.config.database.resolved_path}",
            "AI 聊天 / Agent / MCP 已接入（DeepSeek API Key 在 config.yaml 配置）",
        ):
            label = QLabel(text)
            label.setObjectName("AboutText")
            about_layout.addWidget(label)
        layout.addWidget(about)

        layout.addStretch(1)

    def _make_group(self, text: str) -> tuple[QFrame, QVBoxLayout]:
        """设置分组卡片，返回 (frame, 内容布局)。"""
        frame = QFrame()
        frame.setObjectName("SettingsGroup")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        header = QLabel(text)
        header.setObjectName("SettingsGroupTitle")
        layout.addWidget(header)
        return frame, layout

    # ---- 交互 ----
    def _on_pin_changed(self, checked: bool) -> None:
        self.context.config.app.always_on_top = checked
        self._save()

    def _on_sound_changed(self, checked: bool) -> None:
        self.context.config.reminder.sound_enabled = checked
        self._save()

    def _on_pet_changed(self, checked: bool) -> None:
        """桌宠开关：更新配置、通知主窗口显隐、写回 yaml。"""
        self.context.config.app.show_pet = checked
        if self.on_pet_toggled is not None:
            self.on_pet_toggled(checked)
        self._save()

    # ---- 字体（V2.1） ----
    def _on_font_scale(self, index: int) -> None:
        """字体大小缩放（80%-130%），保存后重启生效。"""
        pct = self.font_scale_combo.itemData(index)
        if pct is not None:
            self.context.config.app.font_scale = pct / 100.0
            self._save()

    def _on_font_family(self, index: int) -> None:
        """字体选择（思源黑体+Inter / 系统默认），保存后重启生效。"""
        family = self.font_family_combo.itemData(index)
        if family is not None:
            self.context.config.app.font_family = family
            self._save()

    def _save(self) -> None:
        from core.config import save_config

        # 仅持久化设置相关节，避免覆盖 ai 节（防止清空用户手工填写的 api_key）
        save_config(self.context.config, sections=("app", "reminder"))
