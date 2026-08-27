"""设置页：基础设置（启动置顶 / 提醒声音）与应用信息。

修改即时生效并写回 config.yaml（save_config 保留未知字段）。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app.app_context import AppContext


class SettingsView(QWidget):
    """设置管理面板（主窗口「设置」页）。"""

    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.context = context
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

        hint = QLabel("提示：置顶可随时通过标题栏 ▲ 按钮切换；设置会保存到 config.yaml")
        hint.setObjectName("PageHint")
        hint.setWordWrap(True)
        general_layout.addWidget(hint)
        layout.addWidget(general)

        # ---- 关于 ----
        about, about_layout = self._make_group("关于")

        for text in (
            f"应用：{self.context.config.app.name} 桌面助手 v0.1.0 (MVP)",
            f"数据文件：{self.context.config.database.resolved_path}",
            "AI 能力将在 Phase 2 接入（DeepSeek API）",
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

    def _save(self) -> None:
        from core.config import save_config

        save_config(self.context.config)
